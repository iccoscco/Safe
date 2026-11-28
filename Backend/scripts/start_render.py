"""Prepara PostgreSQL y arranca la API en un servicio Docker de Render."""

import asyncio
import os
import secrets
import subprocess
import sys

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url


def main() -> None:
    owner_url = make_url(os.environ.pop("RENDER_DATABASE_URL"))
    api_password = os.environ.pop("GSTI_API_PASSWORD")
    admin_email = os.environ.pop("GSTI_INITIAL_ADMIN_EMAIL", "").strip()
    if not api_password:
        raise RuntimeError("GSTI_API_PASSWORD debe tener un valor")

    role = "gsti_api"
    migration_url = owner_url.set(drivername="postgresql+psycopg")
    migration_env = {**os.environ, "MIGRATION_DATABASE_URL": migration_url.render_as_string(hide_password=False)}
    with psycopg.connect(
        owner_url.set(drivername="postgresql").render_as_string(hide_password=False),
        autocommit=True,
    ) as owner:
        # Mantiene los despliegues concurrentes fuera de la preparación y migración.
        owner.execute("SELECT pg_advisory_lock(%s)", (0x475354494D494752,))
        if not owner.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
            owner.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(role), sql.Literal(api_password)
                )
            )
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=migration_env, check=True)

    api_url = owner_url.set(drivername="postgresql+asyncpg", username=role, password=api_password)
    os.environ["DATABASE_URL"] = api_url.render_as_string(hide_password=False)
    if admin_email:
        if not os.environ.get("GOOGLE_CLIENT_ID"):
            raise RuntimeError("GSTI_INITIAL_ADMIN_EMAIL requiere GOOGLE_CLIENT_ID")
        from scripts.create_admin import create_staff_user

        if asyncio.run(create_staff_user(admin_email, "Administración de Safe", "admin", secrets.token_urlsafe(48))):
            print("Cuenta administradora inicial creada para Google.", flush=True)

    os.execv(
        sys.executable,
        [
            sys.executable, "-m", "uvicorn", "app.main:app",
            "--host", "0.0.0.0", "--port", os.environ["PORT"],
            "--workers", "1", "--proxy-headers",
        ],
    )


if __name__ == "__main__":
    main()
