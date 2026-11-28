"""Verificación de credenciales de Google Identity Services."""
import hmac
from dataclasses import dataclass

import jwt
from fastapi import HTTPException, status
from fastapi.concurrency import run_in_threadpool

from app.config import get_settings
from app.services.security import sha256_hex

_KEYS = jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", timeout=5)
_ISSUERS = ("https://accounts.google.com", "accounts.google.com")


@dataclass(frozen=True)
class GoogleIdentity:
    subject: str
    email: str
    authoritative_email: bool


def verify_google_identity(credential: str, verifier: str, client_id: str) -> GoogleIdentity:
    header = jwt.get_unverified_header(credential)
    if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str) or not header["kid"]:
        raise jwt.InvalidTokenError("Encabezado de Google inválido")

    key = _KEYS.get_signing_key_from_jwt(credential).key
    claims = jwt.decode(
        credential,
        key,
        algorithms=["RS256"],
        audience=client_id,
        issuer=_ISSUERS,
        options={"require": ["aud", "iss", "exp", "iat", "sub", "nonce"], "strict_aud": True},
    )
    nonce = claims["nonce"]
    if not isinstance(nonce, str) or not hmac.compare_digest(nonce.encode(), sha256_hex(verifier).encode()):
        raise jwt.InvalidTokenError("La solicitud no coincide con el inicio de sesión")

    subject = claims["sub"]
    email = claims.get("email")
    if not isinstance(subject, str) or not subject:
        raise jwt.InvalidTokenError("Falta el identificador de la cuenta de Google")
    if not isinstance(email, str) or not email or claims.get("email_verified") is not True:
        raise jwt.InvalidTokenError("Cuenta de Google sin identidad verificable")

    email = email.lower()
    hosted_domain = claims.get("hd")
    return GoogleIdentity(subject, email, email.endswith("@gmail.com") or bool(
        isinstance(hosted_domain, str) and hosted_domain
    ))


async def checked_google_identity(credential: str, verifier: str) -> GoogleIdentity:
    client_id = get_settings().google_client_id
    if not client_id:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "El acceso con Google aún no está configurado")
    try:
        return await run_in_threadpool(verify_google_identity, credential, verifier, client_id)
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Google no está disponible. Inténtalo de nuevo.") from None
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No se pudo verificar esta cuenta de Google") from None
