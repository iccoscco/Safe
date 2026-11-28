"""Autenticación y gestión del personal (dashboard)."""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_staff, require_roles
from app.config import get_settings
from app.db import get_session
from app.models import StaffUser
from app.schemas import GoogleLoginIn, LoginIn, LoginOptionsOut, StaffCreateIn, StaffOut, TokenOut
from app.services.audit import audit
from app.services.auth_limits import clear_password_limit, limit_password, limit_source
from app.services.google_sign_in import checked_google_identity
from app.services.security import STAFF_ROLES, create_staff_token, hash_password, hash_password_async, verify_password_async

router = APIRouter(prefix="/auth", tags=["auth"])

# Hash fijo para igualar el tiempo de respuesta cuando el correo no existe
_DUMMY_HASH = hash_password("timing-equalizer-not-a-real-password")


async def _issue_session(session: AsyncSession, staff: StaffUser, method: str) -> TokenOut:
    audit(session, staff.id, "login", "staff", str(staff.id), method=method)
    await session.commit()
    return TokenOut(
        access_token=create_staff_token(str(staff.id), staff.role),
        role=staff.role,
        expires_in_minutes=get_settings().jwt_expire_minutes,
    )


@router.get("/options", response_model=LoginOptionsOut)
async def login_options() -> LoginOptionsOut:
    return LoginOptionsOut(google_client_id=get_settings().google_client_id or None)


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, request: Request, session: AsyncSession = Depends(get_session)) -> TokenOut:
    reservation = await limit_password(request, "staff-password", body.email)
    staff = await session.scalar(select(StaffUser).where(StaffUser.email == body.email.lower()))
    ok = await verify_password_async(body.password, staff.password_hash if staff else _DUMMY_HASH)
    if staff is None or not ok or not staff.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Correo o contraseña incorrectos")
    await clear_password_limit(session, reservation)
    return await _issue_session(session, staff, "password")


@router.post("/google", response_model=TokenOut)
async def google_login(body: GoogleLoginIn, request: Request, session: AsyncSession = Depends(get_session)) -> TokenOut:
    await limit_source(request, "staff-google")
    identity = await checked_google_identity(body.credential, body.verifier)
    if not identity.authoritative_email:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No se pudo verificar esta cuenta de Google")

    denied = HTTPException(status.HTTP_403_FORBIDDEN, "Esta cuenta de Google no tiene acceso al tablero")
    staff = await session.scalar(select(StaffUser).where(StaffUser.email == identity.email).with_for_update())
    if staff is None or not staff.is_active or staff.role not in STAFF_ROLES:
        raise denied
    if staff.google_subject is not None and staff.google_subject != identity.subject:
        raise denied

    staff.google_subject = identity.subject
    try:
        return await _issue_session(session, staff, "google")
    except IntegrityError:
        await session.rollback()
        raise denied from None


@router.get("/me", response_model=StaffOut)
async def me(staff: StaffUser = Depends(current_staff)) -> StaffUser:
    return staff


@router.get("/staff", response_model=list[StaffOut])
async def list_staff(
    _: StaffUser = Depends(require_roles("admin")), session: AsyncSession = Depends(get_session),
) -> list[StaffUser]:
    return list((await session.scalars(select(StaffUser).where(StaffUser.role.in_(STAFF_ROLES))
                                      .order_by(StaffUser.full_name, StaffUser.email))).all())


@router.post("/staff", response_model=StaffOut, status_code=201)
async def create_staff(
    body: StaffCreateIn,
    admin: StaffUser = Depends(require_roles("admin")),
    session: AsyncSession = Depends(get_session),
) -> StaffUser:
    if body.google_only and not get_settings().google_client_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Configura el cliente web de Google para crear este acceso")
    password = secrets.token_urlsafe(48) if body.google_only else body.password
    user = StaffUser(email=body.email.lower(), full_name=body.full_name, role=body.role,
                     password_hash=await hash_password_async(password))
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ya existe un usuario con ese correo") from None
    audit(session, admin.id, "staff.create", "staff", str(user.id), role=body.role,
          method="google" if body.google_only else "password")
    await session.commit()
    return user
