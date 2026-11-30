"""Autenticación de Android para el uso personal y la participación en el estudio."""
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import bearer, current_app_account_id
from app.api.devices import issue_device_session
from app.db import get_session
from app.models import AppAccount, AppSession, Device, Participant, ParticipantAccount, StudyRequest
from app.schemas import (
    AppLoginOut, DeviceRegisterOut, MobileGoogleLoginIn, MobileInstallationIn, MobilePasswordLoginIn, MobileRegisterIn,
)
from app.services.auth_limits import clear_password_limit, limit_password, limit_source
from app.services.crypto import app_email_hmac, app_google_hmac, participant_email_hmac, participant_google_hmac
from app.services.google_sign_in import checked_google_identity
from app.services.security import hash_password, hash_password_async, new_device_token, sha256_hex, verify_password_async

router = APIRouter(prefix="/mobile/auth", tags=["mobile auth"])
_DUMMY_HASH = hash_password("participant-timing-placeholder")
_APP_SESSION_TTL = timedelta(days=30)
_APP_TOKEN_PREFIX = "app_"


def _denied() -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Correo o credenciales incorrectos")


async def _find_participant_account(session: AsyncSession, email: str) -> ParticipantAccount | None:
    return await session.scalar(select(ParticipantAccount).join(Participant).where(
        ParticipantAccount.email_hmac == participant_email_hmac(email), Participant.status != "withdrawn",
    ))


async def _start_study_session(
    session: AsyncSession,
    account: ParticipantAccount,
    body: MobileInstallationIn,
    previous_device: HTTPAuthorizationCredentials | None,
    *,
    method: str,
    google_subject_hash: str | None = None,
) -> DeviceRegisterOut:
    participant = await session.get(Participant, account.participant_id, with_for_update=True)
    if participant is None or participant.status == "withdrawn":
        raise _denied()
    verified_hash = account.password_hash
    account = await session.get(ParticipantAccount, participant.id, populate_existing=True)
    if account is None or (method == "password" and account.password_hash != verified_hash):
        raise _denied()
    if google_subject_hash is not None:
        if account.google_subject_hmac not in (None, google_subject_hash):
            raise _denied()
        account.google_subject_hmac = google_subject_hash

    return await _start_participant_device(session, participant, body, previous_device, method=method)


async def _start_participant_device(
    session: AsyncSession, participant: Participant, body: MobileInstallationIn,
    previous_device: HTTPAuthorizationCredentials | None, *, method: str,
    chat_account_id: uuid.UUID | None = None,
) -> DeviceRegisterOut:
    if body.pending_participant_code and body.pending_participant_code != participant.code:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Hay envíos pendientes de otra cuenta. Entra con esa cuenta para enviarlos.")

    device = await session.scalar(select(Device).where(
        Device.participant_id == participant.id, Device.installation_id == body.installation_id,
    ).with_for_update())
    if device is None and previous_device is not None and previous_device.credentials.startswith("dev_"):
        device = await session.scalar(select(Device).where(
            Device.participant_id == participant.id, Device.installation_id.is_(None),
            Device.token_hash == sha256_hex(previous_device.credentials),
        ).with_for_update())
    if device is not None and device.revoked_at is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Este dispositivo fue revocado. Contacta al equipo del estudio.")

    try:
        result = await issue_device_session(session, participant, body, method=method, device=device,
                                            installation_id=body.installation_id, chat_account_id=chat_account_id)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise _denied() from None
    return result


async def _start_app_session(session: AsyncSession, account_id: uuid.UUID, installation_id: uuid.UUID) -> AppLoginOut:
    token = _APP_TOKEN_PREFIX + secrets.token_urlsafe(32)
    token_hash = sha256_hex(token)
    expires_at = datetime.now(UTC) + _APP_SESSION_TTL
    await session.execute(insert(AppSession).values(
        account_id=account_id, installation_id=installation_id, token_hash=token_hash, expires_at=expires_at,
    ).on_conflict_do_update(index_elements=[AppSession.account_id, AppSession.installation_id],
                            set_={"token_hash": token_hash, "expires_at": expires_at}))
    await session.commit()
    return AppLoginOut(account_id=account_id, session_token=token)


async def _resume_personal_account(
    session: AsyncSession, account_id: uuid.UUID, body: MobileInstallationIn,
    previous_device: HTTPAuthorizationCredentials | None, *, method: str,
) -> DeviceRegisterOut | AppLoginOut:
    participant = await session.scalar(
        select(Participant).join(StudyRequest, StudyRequest.participant_id == Participant.id)
        .where(StudyRequest.account_id == account_id, StudyRequest.status == "approved",
               Participant.status != "withdrawn")
        .with_for_update(of=Participant)
    )
    if participant is not None:
        return await _start_participant_device(session, participant, body, previous_device, method=method,
                                               chat_account_id=account_id)
    return await _start_app_session(session, account_id, body.installation_id)


@router.post("/register", response_model=AppLoginOut, status_code=201)
async def register(
    body: MobileRegisterIn, request: Request, session: AsyncSession = Depends(get_session),
) -> AppLoginOut:
    await limit_source(request, "mobile-register", registration=True)
    password_hash = await hash_password_async(body.password)
    account_id = await session.scalar(insert(AppAccount).values(
        password_email_hmac=app_email_hmac(body.email), password_hash=password_hash,
    ).on_conflict_do_nothing(index_elements=[AppAccount.password_email_hmac]).returning(AppAccount.id))
    if account_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe una cuenta con ese correo. Inicia sesión.")
    return await _start_app_session(session, account_id, body.installation_id)


@router.post("/login", response_model=DeviceRegisterOut | AppLoginOut)
async def password_login(
    body: MobilePasswordLoginIn, request: Request,
    previous_device: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> DeviceRegisterOut | AppLoginOut:
    reservation = await limit_password(request, "mobile-password", body.email)
    study_account = await _find_participant_account(session, body.email)
    account = await session.scalar(select(AppAccount).where(AppAccount.password_email_hmac == app_email_hmac(body.email)))
    study_hash = study_account.password_hash if study_account else None
    personal_hash = account.password_hash if account else None
    # Una solicitud fallida hace el mismo trabajo para correos con y sin cuenta del estudio.
    study_ok = await verify_password_async(body.password, study_hash or _DUMMY_HASH)
    personal_ok = await verify_password_async(body.password, personal_hash or _DUMMY_HASH)
    if study_account is not None and study_hash and study_ok:
        await clear_password_limit(session, reservation)
        return await _start_study_session(session, study_account, body, previous_device, method="password")
    if account is None or not personal_hash or not personal_ok:
        raise _denied()
    await clear_password_limit(session, reservation)
    return await _resume_personal_account(session, account.id, body, previous_device, method="password")


@router.post("/google", response_model=DeviceRegisterOut | AppLoginOut)
async def google_login(
    body: MobileGoogleLoginIn, request: Request,
    previous_device: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> DeviceRegisterOut | AppLoginOut:
    await limit_source(request, "mobile-google")
    identity = await checked_google_identity(body.credential, body.verifier)
    if identity.authoritative_email:
        study_account = await _find_participant_account(session, identity.email)
        study_hash = participant_google_hmac(identity.subject)
        if study_account is not None and study_account.google_subject_hmac == study_hash:
            return await _start_study_session(session, study_account, body, previous_device, method="google",
                                              google_subject_hash=study_hash)
        if study_account is not None and study_account.google_subject_hmac is None:
            already_assigned = await session.scalar(select(ParticipantAccount.participant_id).where(
                ParticipantAccount.google_subject_hmac == study_hash,
            ))
            if already_assigned is None:
                return await _start_study_session(session, study_account, body, previous_device, method="google",
                                                  google_subject_hash=study_hash)

    subject_hash = app_google_hmac(identity.subject)
    account_id = await session.scalar(select(AppAccount.id).where(AppAccount.google_subject_hmac == subject_hash))
    if account_id is None:
        account_id = await session.scalar(insert(AppAccount).values(google_subject_hmac=subject_hash)
                                          .on_conflict_do_nothing(index_elements=[AppAccount.google_subject_hmac])
                                          .returning(AppAccount.id))
    if account_id is None:
        # Una primera sesión concurrente pudo crear la cuenta mientras esperábamos la restricción única.
        account_id = await session.scalar(select(AppAccount.id).where(AppAccount.google_subject_hmac == subject_hash))
    if account_id is None:
        raise _denied()
    return await _resume_personal_account(session, account_id, body, previous_device, method="google")


@router.get("/me", status_code=204)
async def app_session(_: uuid.UUID = Depends(current_app_account_id)) -> Response:
    return Response(status_code=204)


@router.post("/logout", status_code=204)
async def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> Response:
    if credentials is None:
        raise _denied()
    token_hash = sha256_hex(credentials.credentials)
    if credentials.credentials.startswith(_APP_TOKEN_PREFIX):
        await session.execute(delete(AppSession).where(AppSession.token_hash == token_hash))
    elif credentials.credentials.startswith("dev_"):
        await session.execute(update(Device).where(
            Device.token_hash == token_hash, Device.installation_id.is_not(None),
        ).values(token_hash=sha256_hex(new_device_token())))
    else:
        raise _denied()
    await session.commit()
    return Response(status_code=204)
