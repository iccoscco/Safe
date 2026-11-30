"""Enrolamiento, consulta y retiro de participantes (solo personal)."""
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.deps import require_roles
from app.catalog import INSTRUMENTS_BY_CODE
from app.config import get_settings
from app.db import get_session
from app.models import (
    Alert, ChatConversation, Device, EmaPrompt, ItemResponse, ModelPrediction, Participant, ParticipantAccount, ParticipantIdentity,
    QuestionnaireResponse, SensorObservation, StaffUser, StudyRequest,
)
from app.schemas import (
    DeviceOut, EmaPromptOut, EmaScheduleIn, EnrollmentOut, ExperimentalPredictionOut, HealthConnectMetric,
    HealthObservationOut, IdentityOut, ItemResponseOut, PageOut, ParticipantAccessIn, ParticipantCreateIn,
    ParticipantOut, ParticipantSummary, PersonWeekFeatures, PredictionOut, QuestionnaireOut, WithdrawIn,
)
from app.services import crypto, experimental_predictions
from app.services.audit import audit
from app.services.ema import build_schedule
from app.services.security import hash_password_async, new_enrollment_code, sha256_hex

router = APIRouter(prefix="/participants", tags=["participants"])

ENROLL_TTL = timedelta(days=7)
any_staff = require_roles("admin", "clinician", "researcher")
enrollers = require_roles("admin", "researcher")
clinical = require_roles("admin", "clinician")
UPCOMING_EMA = ("scheduled", "delivered")


async def get_participant(session: AsyncSession, code: str, *, lock: bool = False) -> Participant:
    query = select(Participant).where(Participant.code == code.upper())
    p = await session.scalar(query.with_for_update() if lock else query)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Participante no encontrado")
    return p


def _issue_code(p: Participant) -> str:
    code = new_enrollment_code()
    p.enrollment_code_hash = sha256_hex(code)
    p.enrollment_code_expires_at = datetime.now(UTC) + ENROLL_TTL
    return code


async def _save_app_access(
    session: AsyncSession, p: Participant, access: ParticipantAccessIn, staff: StaffUser,
) -> None:
    email_hash = crypto.participant_email_hmac(access.email)
    account = await session.get(ParticipantAccount, p.id)
    if account is None:
        account = ParticipantAccount(participant_id=p.id, email_hmac=email_hash)
        session.add(account)
    elif account.email_hmac != email_hash:
        raise HTTPException(status.HTTP_409_CONFLICT, "Usa el correo que ya se autorizó para este participante")
    if access.password is not None:
        account.password_hash = await hash_password_async(access.password)
    try:
        await session.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ese correo ya tiene acceso con otro participante") from None
    audit(session, staff.id, "participant.app_access", "participant", p.code,
          password_updated=access.password is not None)


@router.post("", response_model=EnrollmentOut, status_code=201)
async def enroll(
    body: ParticipantCreateIn,
    staff: StaffUser = Depends(enrollers),
    session: AsyncSession = Depends(get_session),
) -> EnrollmentOut:
    p = Participant(consent_version=body.consent_version, cohort=body.cohort, age_band=body.age_band,
                    sex=body.sex, semester=body.semester, assent_at=body.assent_at,
                    guardian_consent_at=body.guardian_consent_at)
    code = _issue_code(p) if body.app_access is None else None
    session.add(p)
    await session.flush()

    if body.identity is not None:
        idn = body.identity
        try:
            vault = ParticipantIdentity(
                participant_id=p.id,
                student_code_hmac=crypto.student_code_hmac(idn.student_code) if idn.student_code else None,
                full_name_enc=crypto.encrypt(idn.full_name),
                email_enc=crypto.encrypt(str(idn.email) if idn.email else None),
                phone_enc=crypto.encrypt(idn.phone),
            )
        except crypto.IdentityKeyMissing:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                                "Bóveda de identidad no configurada (IDENTITY_ENCRYPTION_KEY)") from None
        session.add(vault)
        try:
            await session.flush()
        except IntegrityError:
            raise HTTPException(status.HTTP_409_CONFLICT, "Ese código de estudiante ya está inscrito") from None

    if body.app_access is not None:
        await _save_app_access(session, p, body.app_access, staff)

    audit(session, staff.id, "participant.enroll", "participant", p.code, with_identity=body.identity is not None)
    await session.commit()
    await session.refresh(p)
    return EnrollmentOut(participant=ParticipantOut.model_validate(p), enrollment_code=code,
                         enrollment_code_expires_at=p.enrollment_code_expires_at)


@router.put("/{code}/app-access", status_code=204)
async def configure_app_access(
    code: str, body: ParticipantAccessIn, staff: StaffUser = Depends(enrollers),
    session: AsyncSession = Depends(get_session),
) -> Response:
    p = await get_participant(session, code, lock=True)
    if p.status == "withdrawn":
        raise HTTPException(status.HTTP_409_CONFLICT, "Participante retirado")
    await _save_app_access(session, p, body, staff)
    p.enrollment_code_hash = None
    p.enrollment_code_expires_at = None
    await session.commit()
    return Response(status_code=204)


@router.get("", response_model=list[ParticipantOut])
async def list_participants(
    status_filter: str | None = None,
    _: StaffUser = Depends(any_staff),
    session: AsyncSession = Depends(get_session),
) -> list[Participant]:
    q = select(Participant).order_by(Participant.code)
    if status_filter:
        q = q.where(Participant.status == status_filter)
    return list((await session.scalars(q)).all())


@router.get("/{code}", response_model=ParticipantSummary)
async def participant_summary(
    code: str, _: StaffUser = Depends(any_staff), session: AsyncSession = Depends(get_session),
) -> ParticipantSummary:
    p = await get_participant(session, code)
    since = datetime.now(UTC) - timedelta(days=7)
    devices, last_seen = (await session.execute(
        select(func.count(Device.id), func.max(Device.last_seen_at)).where(Device.participant_id == p.id)
    )).one()
    obs7 = await session.scalar(select(func.count(SensorObservation.id)).where(
        SensorObservation.participant_id == p.id, SensorObservation.window_start >= since))
    responses = await session.scalar(select(func.count(QuestionnaireResponse.id)).where(
        QuestionnaireResponse.participant_id == p.id))
    open_alerts = await session.scalar(select(func.count(Alert.id)).where(
        Alert.participant_id == p.id, Alert.status.in_(["open", "acknowledged"])))
    adherence = await session.scalar(
        text("SELECT adherence FROM analytics.v_ema_adherence WHERE participant_code = :c"), {"c": p.code})
    return ParticipantSummary(
        participant=ParticipantOut.model_validate(p), devices=devices, last_seen_at=last_seen,
        observations_last_7d=obs7 or 0, responses_total=responses or 0, open_alerts=open_alerts or 0,
        ema_adherence=adherence,
    )


@router.post("/{code}/enrollment-code", response_model=EnrollmentOut)
async def regenerate_enrollment_code(
    code: str, staff: StaffUser = Depends(enrollers), session: AsyncSession = Depends(get_session),
) -> EnrollmentOut:
    p = await get_participant(session, code, lock=True)
    if p.status == "withdrawn":
        raise HTTPException(status.HTTP_409_CONFLICT, "Participante retirado")
    if await session.get(ParticipantAccount, p.id) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "El participante ya tiene acceso por cuenta")
    new_code = _issue_code(p)
    audit(session, staff.id, "participant.enrollment_code", "participant", p.code)
    await session.commit()
    return EnrollmentOut(participant=ParticipantOut.model_validate(p), enrollment_code=new_code,
                         enrollment_code_expires_at=p.enrollment_code_expires_at)


@router.get("/{code}/identity", response_model=IdentityOut)
async def reveal_identity(
    code: str,
    staff: StaffUser = Depends(clinical),
    session: AsyncSession = Depends(get_session),
) -> IdentityOut:
    """Solo para derivación. Cada consulta queda en la bitácora de auditoría."""
    p = await get_participant(session, code)
    vault = await session.get(ParticipantIdentity, p.id)
    if vault is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sin datos de contacto en la bóveda")
    try:
        out = IdentityOut(participant_code=p.code, full_name=crypto.decrypt(vault.full_name_enc),
                          email=crypto.decrypt(vault.email_enc), phone=crypto.decrypt(vault.phone_enc))
    except crypto.IdentityKeyMissing:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Bóveda de identidad no configurada") from None
    audit(session, staff.id, "identity.reveal", "participant", p.code)
    await session.commit()
    return out


@router.get("/{code}/devices", response_model=list[DeviceOut])
async def list_devices(
    code: str, _: StaffUser = Depends(any_staff), session: AsyncSession = Depends(get_session),
) -> list[Device]:
    p = await get_participant(session, code)
    return list((await session.scalars(select(Device).where(Device.participant_id == p.id))).all())


@router.get("/{code}/health-observations", response_model=PageOut[HealthObservationOut])
async def health_observations(
    code: str, response: Response, metric: HealthConnectMetric = "steps",
    page: int = Query(default=1, ge=1, le=2_000_000_000), size: int = Query(default=20, ge=1, le=100),
    _: StaffUser = Depends(clinical), session: AsyncSession = Depends(get_session),
) -> PageOut[HealthObservationOut]:
    participant = await get_participant(session, code)
    filters = (
        SensorObservation.participant_id == participant.id,
        SensorObservation.source.in_(
            ("health_connect", "fitpro", "gadgetbridge") if metric == "steps" else ("health_connect",)
        ),
        SensorObservation.metric == metric,
    )
    response.headers["Cache-Control"] = "private, no-store"
    total = await session.scalar(select(func.count()).select_from(SensorObservation).where(*filters))
    rows = await session.scalars(
        select(SensorObservation).where(*filters).order_by(SensorObservation.window_start.desc(), SensorObservation.id.desc())
        .offset((page - 1) * size).limit(size)
    )
    return PageOut(items=[HealthObservationOut.model_validate(row) for row in rows], total=total)


@router.get("/{code}/responses", response_model=list[QuestionnaireOut])
async def list_responses(
    code: str, instrument: str | None = None,
    _: StaffUser = Depends(any_staff), session: AsyncSession = Depends(get_session),
) -> list[QuestionnaireResponse]:
    p = await get_participant(session, code)
    q = (select(QuestionnaireResponse).where(QuestionnaireResponse.participant_id == p.id)
         .order_by(QuestionnaireResponse.completed_at.desc()))
    if instrument:
        q = q.where(QuestionnaireResponse.instrument_code == instrument)
    return list((await session.scalars(q)).all())


@router.get("/{code}/responses/{response_id}/items", response_model=list[ItemResponseOut])
async def response_items(
    code: str, response_id: uuid.UUID, staff: StaffUser = Depends(clinical),
    session: AsyncSession = Depends(get_session),
) -> list[ItemResponse]:
    p = await get_participant(session, code)
    response = await session.scalar(select(QuestionnaireResponse.id).where(
        QuestionnaireResponse.id == response_id, QuestionnaireResponse.participant_id == p.id))
    if response is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Respuesta no encontrada")
    items = list((await session.scalars(select(ItemResponse).where(ItemResponse.response_id == response)
                                        .order_by(ItemResponse.item_no))).all())
    audit(session, staff.id, "questionnaire.items.view", "response", str(response))
    await session.commit()
    return items


@router.get("/{code}/predictions", response_model=PageOut[PredictionOut])
async def prediction_history(
    code: str, page: int = Query(default=1, ge=1, le=2_000_000_000), size: int = Query(default=20, ge=1, le=100),
    _: StaffUser = Depends(clinical), session: AsyncSession = Depends(get_session),
) -> PageOut[PredictionOut]:
    p = await get_participant(session, code)
    condition = ModelPrediction.participant_id == p.id
    total = await session.scalar(select(func.count()).select_from(ModelPrediction).where(condition))
    rows = await session.scalars(select(ModelPrediction).where(condition)
                                .order_by(ModelPrediction.week_start.desc(), ModelPrediction.created_at.desc(),
                                          ModelPrediction.id.desc()).offset((page - 1) * size).limit(size))
    return PageOut(items=[PredictionOut.model_validate(row) for row in rows], total=total)


@router.post("/{code}/predictions/estimate", response_model=ExperimentalPredictionOut)
async def estimate_prediction(
    code: str, response: Response,
    staff: StaffUser = Depends(clinical), session: AsyncSession = Depends(get_session),
) -> ExperimentalPredictionOut:
    participant = await get_participant(session, code, lock=True)
    if participant.status == "withdrawn":
        raise HTTPException(409, "El participante se retiró del estudio.")
    row = (await session.execute(text(
        "SELECT * FROM analytics.v_person_week_features WHERE participant_code = :code "
        "ORDER BY week_start DESC LIMIT 1"
    ), {"code": participant.code})).mappings().first()
    if row is None:
        raise HTTPException(409, "Todavía no hay datos semanales para calcular una estimación.")
    features = PersonWeekFeatures.model_validate(row)
    try:
        result = await run_in_threadpool(experimental_predictions.estimate, features)
    except experimental_predictions.NoObservedIndicators:
        raise HTTPException(409, "Todavía no hay indicadores registrados para calcular una estimación.") from None
    except experimental_predictions.ModelUnavailable:
        raise HTTPException(503, "El modelo experimental no está disponible.") from None

    audit(session, staff.id, "predictions.estimate", "participant", participant.code,
          week_start=features.week_start.isoformat())
    await session.commit()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/{code}/ema-schedule", response_model=PageOut[EmaPromptOut])
async def ema_calendar(
    code: str, view: Literal["upcoming", "all"] = "upcoming",
    page: int = Query(default=1, ge=1, le=2_000_000_000), size: int = Query(default=20, ge=1, le=100),
    _: StaffUser = Depends(any_staff), session: AsyncSession = Depends(get_session),
) -> PageOut[EmaPromptOut]:
    p = await get_participant(session, code)
    conditions = [EmaPrompt.participant_id == p.id]
    order = EmaPrompt.scheduled_at.desc()
    if view == "upcoming":
        conditions.extend([EmaPrompt.status.in_(UPCOMING_EMA), EmaPrompt.expires_at > datetime.now(UTC)])
        order = EmaPrompt.scheduled_at.asc()
    total = await session.scalar(select(func.count()).select_from(EmaPrompt).where(*conditions))
    rows = await session.scalars(select(EmaPrompt).where(*conditions).order_by(order, EmaPrompt.id)
                                .offset((page - 1) * size).limit(size))
    return PageOut(items=[EmaPromptOut.model_validate(row) for row in rows], total=total)


@router.post("/{code}/ema-schedule", response_model=list[EmaPromptOut], status_code=201)
async def create_ema_schedule(
    code: str, body: EmaScheduleIn,
    staff: StaffUser = Depends(enrollers), session: AsyncSession = Depends(get_session),
) -> list[EmaPrompt]:
    p = await get_participant(session, code, lock=True)
    if p.status == "withdrawn":
        raise HTTPException(status.HTTP_409_CONFLICT, "Participante retirado")
    ins = INSTRUMENTS_BY_CODE.get(body.instrument)
    if ins is None or ins.purpose != "ema":
        raise HTTPException(422, "El instrumento debe ser de tipo EMA")
    try:
        slots = build_schedule(body.start_date, body.days, body.prompts_per_day, body.window_start_hour,
                               body.window_end_hour, body.expiry_minutes, get_settings().study_timezone, body.seed)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    prompts = [EmaPrompt(participant_id=p.id, instrument_code=ins.code, scheduled_at=a, expires_at=b)
               for a, b in slots]
    session.add_all(prompts)
    try:
        await session.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya hay avisos programados en esas horas") from None
    audit(session, staff.id, "ema.schedule", "participant", p.code, n=len(prompts))
    await session.commit()
    return prompts


@router.post("/{code}/ema-schedule/{prompt_id}/cancel", response_model=EmaPromptOut)
async def cancel_ema_prompt(
    code: str, prompt_id: uuid.UUID, staff: StaffUser = Depends(enrollers),
    session: AsyncSession = Depends(get_session),
) -> EmaPrompt:
    p = await get_participant(session, code)
    prompt = await session.scalar(select(EmaPrompt).where(EmaPrompt.id == prompt_id, EmaPrompt.participant_id == p.id)
                                  .with_for_update())
    if prompt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aviso no encontrado")
    if prompt.status == "cancelled":
        return prompt
    if prompt.status not in UPCOMING_EMA or prompt.expires_at <= datetime.now(UTC):
        raise HTTPException(status.HTTP_409_CONFLICT, "El aviso ya no está vigente")
    prompt.status = "cancelled"
    audit(session, staff.id, "ema.cancel", "participant", p.code, prompt_id=str(prompt.id))
    await session.commit()
    return prompt


@router.post("/{code}/withdraw", status_code=204)
async def withdraw(
    code: str, body: WithdrawIn,
    staff: StaffUser = Depends(require_roles("admin")), session: AsyncSession = Depends(get_session),
) -> Response:
    """Retiro del consentimiento. purge_data borra todo lo del participante (irreversible)."""
    p = await get_participant(session, code, lock=True)
    now = datetime.now(UTC)
    if body.purge_data:
        audit(session, staff.id, "participant.purge", "participant", p.code, reason=body.reason)
        await session.execute(delete(Participant).where(Participant.id == p.id))
    else:
        p.status = "withdrawn"
        p.withdrawn_at = now
        p.enrollment_code_hash = None
        await session.execute(update(Device).where(Device.participant_id == p.id, Device.revoked_at.is_(None))
                              .values(revoked_at=now))
        await session.execute(update(EmaPrompt).where(EmaPrompt.participant_id == p.id,
                                                      EmaPrompt.status.in_(["scheduled", "delivered"]),
                                                      EmaPrompt.scheduled_at > now)
                              .values(status="cancelled"))
        if body.purge_identity:
            await session.execute(delete(ChatConversation).where(ChatConversation.participant_id == p.id))
            await session.execute(delete(ParticipantIdentity).where(ParticipantIdentity.participant_id == p.id))
            await session.execute(delete(ParticipantAccount).where(ParticipantAccount.participant_id == p.id))
            await session.execute(delete(StudyRequest).where(StudyRequest.participant_id == p.id))
        audit(session, staff.id, "participant.withdraw", "participant", p.code,
              purge_identity=body.purge_identity, reason=body.reason)
    await session.commit()
    return Response(status_code=204)
