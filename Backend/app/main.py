"""Punto de entrada de la API GSTI."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import auth, chat, devices, mobile_auth, participants, staff, study_requests, ws
from app.config import get_settings
from app.db import dispose_engine, get_sessionmaker

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title=s.app_name,
        version="0.1.0",
        description=(
            "Backend del sistema de monitoreo comportamental (EPIS-UNSA). Recibe bioseñales, indicadores del "
            "smartphone y respuestas EMA/cuestionarios en JSON; guarda datos seudonimizados y genera alertas "
            "para revisión por un profesional autorizado. No emite diagnósticos."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=False,
                       allow_methods=["*"], allow_headers=["Authorization", "Content-Type"],
                       expose_headers=["Retry-After"])

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        path = request.url.path
        if path == f"{API_PREFIX}/mobile/chat" or path.startswith(f"{API_PREFIX}/mobile/chat/"):
            return JSONResponse({"detail": "El mensaje o el historial del chat no es válido."}, status_code=422,
                                headers={"Cache-Control": "no-store"})
        credential_post = request.method == "POST" and path in {
            f"{API_PREFIX}/auth/staff", f"{API_PREFIX}/auth/login", f"{API_PREFIX}/auth/google",
            f"{API_PREFIX}/devices/register", f"{API_PREFIX}/participants",
        }
        if credential_post or path.startswith(f"{API_PREFIX}/mobile/auth/") or path.endswith("/app-access"):
            return JSONResponse({"detail": [
                {"loc": err["loc"], "msg": err["msg"], "type": err["type"]} for err in exc.errors()
            ]}, status_code=422)
        return await request_validation_exception_handler(request, exc)

    for r in (auth.router, participants.router, devices.router, mobile_auth.router, staff.router, chat.router):
        app.include_router(r, prefix=API_PREFIX)
    app.include_router(study_requests.mobile_router, prefix=API_PREFIX)
    app.include_router(study_requests.staff_router, prefix=API_PREFIX)
    app.include_router(ws.router)

    @app.get("/health", tags=["ops"])
    async def health() -> dict:
        async with get_sessionmaker()() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok", "environment": s.environment}

    return app


app = create_app()
