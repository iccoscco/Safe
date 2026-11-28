"""Chat de apoyo para las cuentas de la app y participantes activos."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.api.deps import bearer, current_app_account_id, device_from_token
from app.config import get_settings
from app.db import get_sessionmaker
from app.services import chat as support_chat
from app.services.auth_limits import limit_chat

router = APIRouter(prefix="/mobile/chat", tags=["mobile-chat"])


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1, max_length=9)

    @model_validator(mode="after")
    def require_conversation_order(self):
        if self.messages[-1].role != "user" or any(
            message.role != ("assistant" if index % 2 else "user")
            for index, message in enumerate(self.messages)
        ):
            raise ValueError("La conversación debe alternar mensajes y terminar con un mensaje del usuario")
        return self


class ChatReply(BaseModel):
    reply: str
    support_resources: bool = False


async def chat_subject(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    async with get_sessionmaker()() as session:
        if creds and creds.credentials.startswith("dev_"):
            device = await device_from_token(session, creds.credentials)
            if device is None:
                raise HTTPException(401, "Credenciales inválidas", headers={"WWW-Authenticate": "Bearer"})
            if device.participant.status == "withdrawn":
                raise HTTPException(403, "Participante retirado del estudio")
            return f"participant:{device.participant.id}"
        account_id = await current_app_account_id(creds, session)
        return f"app:{account_id}"


@router.get("/status")
async def chat_status(response: Response, _: str = Depends(chat_subject)) -> dict[str, bool]:
    response.headers["Cache-Control"] = "no-store"
    return {"available": bool(get_settings().deepseek_api_key.get_secret_value().strip())}


@router.post("", response_model=ChatReply)
async def chat(body: ChatRequest, response: Response, subject: str = Depends(chat_subject)) -> ChatReply:
    response.headers["Cache-Control"] = "no-store"
    if support_chat.indicates_immediate_risk(body.messages[-1].content):
        return ChatReply(reply=support_chat.URGENT_REPLY, support_resources=True)

    settings = get_settings()
    api_key = settings.deepseek_api_key.get_secret_value().strip()
    if not api_key:
        raise HTTPException(503, "El chat de apoyo todavía no está disponible.")

    await limit_chat(subject)
    try:
        reply = await support_chat.complete([message.model_dump() for message in body.messages],
                                            api_key=api_key, model=settings.deepseek_model)
    except support_chat.ContentFiltered:
        return ChatReply(
            reply="Gracias por escribir. Si te parece, podemos centrarnos en cómo te sientes ahora y qué apoyo "
                  "te vendría bien. También puedes abrir Recursos de ayuda para buscar apoyo humano.",
            support_resources=True,
        )
    except support_chat.ChatUnavailable:
        raise HTTPException(503, "El chat no pudo responder. Intenta más tarde o abre Recursos de ayuda.") from None
    return ChatReply(reply=reply)
