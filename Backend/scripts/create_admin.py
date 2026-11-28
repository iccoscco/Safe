"""Crea el primer usuario administrador del tablero.

Uso:
    python -m scripts.create_admin --email admin@unsa.edu.pe --name "Admin GSTI"
(la contraseña se pide por consola; mínimo 12 caracteres)
Agrega --google para autorizar un correo de Google sin una contraseña compartida.
"""
import argparse
import asyncio
import getpass
import os
import secrets
import sys

from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.db import dispose_engine, get_sessionmaker
from app.models import StaffUser
from app.services.security import hash_password


async def create_staff_user(email: str, name: str, role: str, password: str) -> bool:
    statement = (
        insert(StaffUser)
        .values(email=email.lower(), full_name=name, role=role, password_hash=hash_password(password))
        .on_conflict_do_nothing(index_elements=[StaffUser.email])
        .returning(StaffUser.id)
    )
    try:
        async with get_sessionmaker()() as session:
            created = await session.scalar(statement)
            await session.commit()
            return created is not None
    finally:
        await dispose_engine()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--role", default="admin", choices=["admin", "clinician", "researcher", "service"])
    ap.add_argument("--google", action="store_true", help="Autoriza una cuenta de Google para el tablero")
    args = ap.parse_args()
    if args.google:
        if args.role == "service" or not get_settings().google_client_id:
            ap.error("--google requiere GOOGLE_CLIENT_ID y un rol de personal del tablero")
        pwd = secrets.token_urlsafe(48)
    else:
        pwd = os.environ.get("GSTI_ADMIN_PASSWORD") or getpass.getpass("Contraseña (mín. 12): ")
    if len(pwd) < 12:
        sys.exit("La contraseña debe tener al menos 12 caracteres")
    if not asyncio.run(create_staff_user(args.email, args.name, args.role, pwd)):
        sys.exit(f"Ya existe {args.email}")
    print(f"Usuario {args.role} creado: {args.email}")
