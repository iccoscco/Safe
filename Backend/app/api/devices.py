"""Endpoints que usa la app móvil (autenticados con token de dispositivo)."""
import json
import uuid
from functools import lru_cache
from pathlib import Path
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DeviceContext, current_device, require_roles
from app.catalog import INSTRUMENTS, METRICS
from app.db import get_session
from app.models import Device, EmaPrompt, Participant, StaffUser
from app.schemas import (
    DeviceMetadata, DeviceOut, DeviceRegisterIn, DeviceRegisterOut, EmaPromptOut, IngestResultOut, QuestionnaireAckOut,
    QuestionnaireIn, SensorBatchIn,
)
from app.services.audit import audit
from app.services.auth_limits import limit_source
from app.services.ingest import BatchConflict, ingest_batch
from app.services.questionnaires import ResponseConflict, submit_response
from app.services.scoring import ScoringError
from app.services.security import new_device_token, normalize_enrollment_code, sha256_hex

router = APIRouter(tags=["device"])
MAX_DEVICES_PER_PARTICIPANT = 3


@router.post("/devices/register", response_model=DeviceRegisterOut, status_code=201)
async def register_device(
    body: DeviceRegisterIn, request: Request, session: AsyncSession = Depends(get_session),
) -> DeviceRegisterOut:
    await limit_source(request, "device-register", registration=True)
    code_hash = sha256_hex(normalize_enrollment_code(body.enrollment_code))
    p = await session.scalar(select(Participant).where(Participant.enrollment_code_hash == code_hash)
                             .with_for_update())
    if p is None or p.enrollment_code_expires_at is None or p.enrollment_code_expires_at < datetime.now(UTC):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Código de enrolamiento inválido o vencido")
    if p.status == "withdrawn":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Participante retirado")
    result = await issue_device_session(session, p, body, method="code")
    await session.commit()
    return result


async def issue_device_session(
    session: AsyncSession, p: Participant, body: DeviceMetadata, *, method: str,
    device: Device | None = None, installation_id: uuid.UUID | None = None,
    chat_account_id: uuid.UUID | None = None,
) -> DeviceRegisterOut:
    """Create or rotate a device token while the caller holds the participant lock."""
    token = new_device_token()
    if device is None:
        await check_device_limit(session, p)
        device = Device(participant_id=p.id, kind=body.kind, platform=body.platform, model=body.model,
                        app_version=body.app_version, installation_id=installation_id, token_hash=sha256_hex(token))
        session.add(device)
        action = "device.register"
    else:
        device.token_hash = sha256_hex(token)
        device.app_version = body.app_version
        device.installation_id = installation_id
        action = "device.login"
    device.chat_account_id = chat_account_id
    await session.flush()
    audit(session, None, action, "participant", p.code, device_id=str(device.id), kind=body.kind, method=method)
    return DeviceRegisterOut(device_id=device.id, participant_code=p.code, device_token=token)


async def check_device_limit(session: AsyncSession, p: Participant) -> None:
    active = (await session.scalars(select(Device.id).where(Device.participant_id == p.id,
                                                            Device.revoked_at.is_(None)))).all()
    if len(active) >= MAX_DEVICES_PER_PARTICIPANT:
        raise HTTPException(status.HTTP_409_CONFLICT, "Límite de dispositivos alcanzado; pedir revocar uno")


@router.get("/devices/me", response_model=DeviceOut)
async def device_me(ctx: DeviceContext = Depends(current_device)) -> Device:
    return ctx.device


@router.post("/devices/{device_id}/revoke", response_model=DeviceOut)
async def revoke_device(
    device_id: str, staff: StaffUser = Depends(require_roles("admin", "researcher")),
    session: AsyncSession = Depends(get_session),
) -> Device:
    dev = await session.get(Device, device_id)
    if dev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dispositivo no encontrado")
    if dev.revoked_at is None:
        dev.revoked_at = datetime.now(UTC)
        audit(session, staff.id, "device.revoke", "device", str(dev.id))
        await session.commit()
    return dev


# ------------------------------------------------------------------ catálogo
@router.get("/catalog/metrics")
async def catalog_metrics() -> list[dict]:
    return [m.__dict__ for m in METRICS]


@router.get("/catalog/instruments")
async def catalog_instruments() -> list[dict]:
    return [{"code": i.code, "name": i.name, "version": i.version, "scoring": i.scoring, "purpose": i.purpose,
             "administration": i.administration,
             "items": [{"item": it.item_no, "code": it.code, "min": it.min_value, "max": it.max_value}
                       for it in i.items]}
            for i in INSTRUMENTS]


# ------------------------------------------------------------------ ingesta
@router.post("/ingest/sensors", response_model=IngestResultOut, status_code=202)
async def ingest_sensors(
    batch: SensorBatchIn, ctx: DeviceContext = Depends(current_device), session: AsyncSession = Depends(get_session),
) -> IngestResultOut:
    received_at = datetime.now(UTC)
    try:
        return await ingest_batch(session, ctx.device, ctx.participant, batch, "rest", received_at)
    except BatchConflict:
        raise HTTPException(status.HTTP_409_CONFLICT, "batch_id ya usado por otro dispositivo") from None
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/questionnaires/responses", response_model=QuestionnaireAckOut, status_code=201)
async def post_response(
    body: QuestionnaireIn, ctx: DeviceContext = Depends(current_device), session: AsyncSession = Depends(get_session),
) -> QuestionnaireAckOut:
    try:
        return await submit_response(session, ctx.device, ctx.participant, body)
    except ResponseConflict as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    except ScoringError as e:
        raise HTTPException(422, str(e)) from None


# ------------------------------------------------------------------ EMA
@router.get("/ema/prompts", response_model=list[EmaPromptOut])
async def upcoming_prompts(
    hours: int = Query(default=48, ge=1, le=168),
    ctx: DeviceContext = Depends(current_device), session: AsyncSession = Depends(get_session),
) -> list[EmaPrompt]:
    """Avisos vigentes y próximos: la app agenda notificaciones locales con esta lista."""
    now = datetime.now(UTC)
    q = (select(EmaPrompt).where(EmaPrompt.participant_id == ctx.participant.id,
                                 EmaPrompt.status.in_(["scheduled", "delivered"]),
                                 EmaPrompt.expires_at > now,
                                 EmaPrompt.scheduled_at <= now + timedelta(hours=hours))
         .order_by(EmaPrompt.scheduled_at))
    return list((await session.scalars(q)).all())


@router.post("/ema/prompts/{prompt_id}/delivered", response_model=EmaPromptOut)
async def mark_delivered(
    prompt_id: str, ctx: DeviceContext = Depends(current_device), session: AsyncSession = Depends(get_session),
) -> EmaPrompt:
    prompt = await session.get(EmaPrompt, prompt_id, with_for_update=True)
    if prompt is None or prompt.participant_id != ctx.participant.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aviso no encontrado")
    if prompt.status == "scheduled":
        prompt.status = "delivered"
        prompt.delivered_at = datetime.now(UTC)
        await session.commit()
    return prompt


# ------------------------------------------------------------------ contenido de cuestionarios
_QDIR = Path(__file__).resolve().parents[2] / "questionnaires"


@lru_cache
def _questionnaires() -> dict[str, dict]:
    out = {}
    for f in sorted(_QDIR.glob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        out[data["backend"]["instrument"]] = data
    return out


@router.get("/catalog/questionnaires")
async def list_questionnaires() -> list[dict]:
    """Cuestionarios disponibles para el chatbot (código del backend, nombre, versión)."""
    return [{"instrument": k, "id": v["id"], "name": v["name"], "version": v["version"]}
            for k, v in _questionnaires().items()]


@router.get("/catalog/questionnaires/{instrument}")
async def get_questionnaire(instrument: str) -> dict:
    """Texto, opciones, saltos y mapeo a ítems del backend. Fuente única para la app."""
    q = _questionnaires().get(instrument.upper().replace("-", ""))
    if q is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cuestionario no encontrado")
    return q
