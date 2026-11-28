"""Límites de acceso persistentes y compartidos por los procesos de la API."""

import ipaddress
import logging
import secrets
from datetime import UTC, datetime, timedelta
from math import ceil

from fastapi import HTTPException, Request
from sqlalchemy import case, delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_sessionmaker
from app.models import AuthAttempt
from app.services.crypto import auth_attempt_hmac

log = logging.getLogger(__name__)


async def _reserve(scope: str, value: str, limit: int, seconds: int) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    key = auth_attempt_hmac(scope, value)
    expires = now + timedelta(seconds=seconds)
    expired = AuthAttempt.expires_at <= now
    statement = insert(AuthAttempt).values(key=key, attempts=1, expires_at=expires)
    statement = statement.on_conflict_do_update(
        index_elements=[AuthAttempt.key],
        set_={
            "attempts": case((expired, 1), else_=AuthAttempt.attempts + 1),
            "expires_at": case((expired, expires), else_=AuthAttempt.expires_at),
        },
        where=or_(expired, AuthAttempt.attempts < limit),
    ).returning(AuthAttempt.attempts, AuthAttempt.expires_at)

    # La reserva se confirma antes de verificar credenciales, incluso si el acceso falla.
    async with get_sessionmaker().begin() as session:
        if secrets.randbelow(64) == 0:
            stale = select(AuthAttempt.key).where(AuthAttempt.expires_at <= now - timedelta(hours=1))
            stale = stale.order_by(AuthAttempt.expires_at).limit(200).with_for_update(skip_locked=True)
            await session.execute(delete(AuthAttempt).where(AuthAttempt.key.in_(stale)))
        row = (await session.execute(statement)).one_or_none()
        if row is None:
            retry_at = await session.scalar(select(AuthAttempt.expires_at).where(AuthAttempt.key == key))
            wait = max(1, ceil((retry_at - now).total_seconds())) if retry_at else seconds
            raise HTTPException(
                429, "Demasiados intentos. Intenta nuevamente más tarde.",
                headers={"Retry-After": str(wait)},
            )
        if row.attempts == limit:
            log.warning("Límite de autenticación alcanzado en %s", scope)
        return key, row.expires_at


async def limit_source(request: Request, route: str, *, registration: bool = False) -> None:
    settings = get_settings()
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if isinstance(address, ipaddress.IPv6Address):
        address = address.ipv4_mapped or ipaddress.ip_network((address, 64), strict=False)
    # Los encabezados reenviados solo los interpreta el servidor ASGI con el proxy de confianza.
    origin = str(address) if address is not None else "unknown"
    limit = settings.auth_registration_attempts if registration else settings.auth_source_attempts
    await _reserve(f"{route}:source", origin, limit, settings.auth_source_window_seconds)


async def limit_password(request: Request, route: str, email: str) -> tuple[str, datetime]:
    await limit_source(request, route)
    settings = get_settings()
    return await _reserve(f"{route}:account", email.strip().lower(),
                          settings.auth_account_attempts, settings.auth_account_window_seconds)


async def clear_password_limit(session: AsyncSession, reservation: tuple[str, datetime]) -> None:
    key, expires = reservation
    await session.execute(delete(AuthAttempt).where(AuthAttempt.key == key, AuthAttempt.expires_at == expires))


async def limit_chat(subject: str) -> None:
    settings = get_settings()
    await _reserve("chat:account", subject, settings.chat_requests_per_account_per_minute, 60)
    await _reserve("chat:global", "all", settings.chat_requests_per_day, 24 * 60 * 60)
