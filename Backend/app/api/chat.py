"""Chat de apoyo para las cuentas de la app y participantes activos."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import bearer, current_app_account_id, device_from_token
from app.config import get_settings
from app.db import get_sessionmaker
from app.models import Alert, AppSession, ChatConversation, ChatTurn, Device, Participant
from app.services import chat as support_chat
from app.services import chat_history, crypto
from app.services.auth_limits import limit_chat
from app.services.questionnaires import alert_event, create_alerts
from app.services.realtime import bus
from app.services.safety import AlertSpec
from app.services.security import sha256_hex

router = APIRouter(prefix="/mobile/chat", tags=["mobile-chat"])
log = logging.getLogger(__name__)
CHAT_ALERT_RULE = "chat_self_harm"
RECENT_CHAT_ALERT = timedelta(minutes=15)


@dataclass(frozen=True)
class ChatSubject:
    rate_limit_key: str
    participant_id: UUID | None = None
    device_id: UUID | None = None
    token_hash: str | None = None
    account_id: UUID | None = None
    history_available: bool = False


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1, max_length=9)
    share_study_alerts: StrictBool = False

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
    offer_study_request: bool | None = None


class ChatTurnIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
    client_id: UUID
    generation: UUID
    share_study_alerts: StrictBool = False


class SavedExchange(ChatReply):
    content: str


class HistoryTurn(SavedExchange):
    id: int


class ChatHistory(BaseModel):
    generation: UUID
    turns: list[HistoryTurn]
    next_before: int | None = None


class TurnReply(ChatReply):
    saved: bool = True


async def chat_subject(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> ChatSubject:
    async with get_sessionmaker()() as session:
        if creds and creds.credentials.startswith("dev_"):
            device = await device_from_token(session, creds.credentials)
            if device is None:
                raise HTTPException(401, "Credenciales inválidas", headers={"WWW-Authenticate": "Bearer"})
            if device.participant.status == "withdrawn":
                raise HTTPException(403, "Participante retirado del estudio")
            return ChatSubject(f"participant:{device.participant.id}", device.participant.id,
                               device.device.id, device.device.token_hash, device.device.chat_account_id,
                               history_available=device.device.installation_id is not None)
        account_id = await current_app_account_id(creds, session)
        return ChatSubject(f"app:{account_id}", token_hash=sha256_hex(creds.credentials), account_id=account_id,
                           history_available=True)


async def record_study_alert(subject: ChatSubject) -> bool:
    try:
        async with asyncio.timeout(4), get_sessionmaker()() as session:
            # Serializa los avisos y los retiros de un mismo participante.
            participant = await session.get(Participant, subject.participant_id, with_for_update=True)
            if participant is None or participant.status == "withdrawn":
                return False
            device_id = await session.scalar(select(Device.id).where(
                Device.id == subject.device_id,
                Device.participant_id == participant.id,
                Device.token_hash == subject.token_hash,
                Device.revoked_at.is_(None),
            ))
            if device_id is None:
                return False
            recent = await session.scalar(select(Alert.id).where(
                Alert.participant_id == participant.id,
                Alert.source_type == "chat",
                Alert.rule_code == CHAT_ALERT_RULE,
                Alert.status.in_(("open", "acknowledged")),
                Alert.created_at >= datetime.now(UTC) - RECENT_CHAT_ALERT,
            ).limit(1))
            if recent is not None:
                return True
            alerts = await create_alerts(session, participant, [AlertSpec(
                CHAT_ALERT_RULE, "high",
                {"action": "Posible riesgo de suicidio o autolesión. Revisar con prioridad según el protocolo del estudio."},
            )], "chat")
            await session.commit()
            bus.publish("alert.created", alert_event(alerts[0], participant.code))
            return True
    except (SQLAlchemyError, TimeoutError):
        log.warning("No se pudo guardar el aviso de seguridad del chat")
        return False


async def urgent_reply(subject: ChatSubject, share_study_alerts: bool) -> ChatReply:
    reply = support_chat.URGENT_REPLY
    offer_study_request = None
    if subject.participant_id is None:
        reply += (" Cuando estés a salvo, puedes solicitar participar si te interesa el seguimiento del equipo "
                  "del estudio. Puedes buscar ayuda ahora con tu cuenta personal.")
        offer_study_request = True
    elif share_study_alerts:
        if await record_study_alert(subject):
            reply += " Hay un aviso para revisión del equipo del estudio. La revisión puede demorar."
        else:
            reply += " El aviso al equipo no pudo registrarse."
    return ChatReply(reply=reply, support_resources=True, offer_study_request=offer_study_request)


@router.get("/status")
async def chat_status(response: Response, subject: ChatSubject = Depends(chat_subject)) -> dict[str, bool]:
    response.headers["Cache-Control"] = "no-store"
    return {"available": bool(get_settings().deepseek_api_key.get_secret_value().strip()), "support_available": True,
            "history_available": subject.history_available}


@router.post("", response_model=ChatReply, response_model_exclude_none=True)
async def chat(body: ChatRequest, response: Response, subject: ChatSubject = Depends(chat_subject)) -> ChatReply:
    response.headers["Cache-Control"] = "no-store"
    return await reply_to_messages(body.messages, subject, body.share_study_alerts)


async def reply_to_messages(
    messages: list[ChatMessage], subject: ChatSubject, share_study_alerts: bool,
) -> ChatReply:
    previous_reply = messages[-2].content if len(messages) > 1 else None
    risk = support_chat.screen_latest_message(messages[-1].content, previous_reply)
    if risk == "self_risk":
        return await urgent_reply(subject, share_study_alerts)

    clarification = ChatReply(reply=support_chat.CLARIFY_REPLY, support_resources=True)
    if risk == "unclear" and len(messages) == 1:
        return clarification

    settings = get_settings()
    api_key = settings.deepseek_api_key.get_secret_value().strip()
    if not api_key:
        if risk == "unclear":
            return clarification
        raise HTTPException(503, "El chat de apoyo todavía no está disponible.")

    try:
        await limit_chat(subject.rate_limit_key)
        screened = await support_chat.complete([message.model_dump() for message in messages],
                                               api_key=api_key, model=settings.deepseek_model)
    except HTTPException as exc:
        if risk == "unclear" and exc.status_code == 429:
            return clarification
        raise
    except support_chat.ContentFiltered:
        if risk == "unclear":
            return clarification
        return ChatReply(
            reply="Gracias por escribir. Si te parece, podemos centrarnos en cómo te sientes ahora y qué apoyo "
                  "te vendría bien. También puedes abrir Recursos de ayuda para buscar apoyo humano.",
            support_resources=True,
        )
    except support_chat.ChatUnavailable:
        if risk == "unclear":
            return clarification
        return ChatReply(
            reply="Gracias por escribir. Safe tiene dificultades para generar una respuesta en este momento. "
                  "Puedes volver a intentar más tarde o abrir Recursos de ayuda si necesitas hablar con alguien.",
            support_resources=True,
        )
    if screened.risk == "self_risk":
        return await urgent_reply(subject, share_study_alerts)
    if screened.risk == "unclear":
        return clarification
    return ChatReply(reply=screened.reply)


async def user_conversation(session: AsyncSession, subject: ChatSubject, *, lock: bool = False) -> ChatConversation:
    if not subject.history_available:
        raise HTTPException(403, "Inicia sesión con tu cuenta para guardar el historial del chat.")
    return await chat_history.conversation(
        session, account_id=subject.account_id, participant_id=subject.participant_id, lock=lock,
    )


def unpack_exchange(row: ChatTurn) -> SavedExchange:
    try:
        return SavedExchange.model_validate_json(crypto.decrypt(row.payload_enc))
    except (crypto.IdentityKeyMissing, ValueError):
        log.warning("No se pudo leer el historial del chat")
        raise HTTPException(503, "No se pudo abrir el historial del chat.") from None


def replay_reply(row: ChatTurn, content: str) -> TurnReply:
    exchange = unpack_exchange(row)
    if exchange.content != content:
        raise HTTPException(409, "Este identificador ya pertenece a otro mensaje.")
    return TurnReply(**exchange.model_dump(exclude={"content"}))


async def session_still_valid(session: AsyncSession, subject: ChatSubject) -> bool:
    if subject.device_id is not None:
        active = await session.scalar(select(Device.id).join(Participant).where(
            Device.id == subject.device_id, Device.token_hash == subject.token_hash,
            Device.revoked_at.is_(None), Device.chat_account_id == subject.account_id,
            Participant.status != "withdrawn",
        ))
    else:
        active = await session.scalar(select(AppSession.account_id).where(
            AppSession.account_id == subject.account_id, AppSession.token_hash == subject.token_hash,
            AppSession.expires_at > datetime.now(UTC),
        ))
    return active is not None


@router.get("/history", response_model=ChatHistory)
async def history(
    response: Response, before: int | None = Query(default=None, gt=0),
    subject: ChatSubject = Depends(chat_subject),
) -> ChatHistory:
    response.headers["Cache-Control"] = "no-store"
    async with get_sessionmaker()() as session:
        room = await user_conversation(session, subject, lock=True)
        rows = await chat_history.recent_turns(session, room.id, 21, before)
        page = [HistoryTurn(id=row.id, **unpack_exchange(row).model_dump()) for row in reversed(rows[:20])]
        await session.commit()
    return ChatHistory(generation=room.generation, turns=page, next_before=page[0].id if len(rows) > 20 else None)


@router.delete("/history", response_model=ChatHistory)
async def clear_history(response: Response, subject: ChatSubject = Depends(chat_subject)) -> ChatHistory:
    response.headers["Cache-Control"] = "no-store"
    async with get_sessionmaker()() as session:
        room = await user_conversation(session, subject, lock=True)
        await session.execute(delete(ChatTurn).where(ChatTurn.conversation_id == room.id))
        room.generation = uuid4()
        await session.commit()
    return ChatHistory(generation=room.generation, turns=[])


@router.post("/turns", response_model=TurnReply, response_model_exclude_none=True)
async def send_turn(body: ChatTurnIn, response: Response, subject: ChatSubject = Depends(chat_subject)) -> TurnReply:
    response.headers["Cache-Control"] = "no-store"
    async with get_sessionmaker()() as session:
        room = await user_conversation(session, subject)
        if room.generation != body.generation:
            raise HTTPException(409, "El historial cambió. Vuelve a cargar el chat.")
        existing = await chat_history.previous_turn(session, room.id, body.client_id)
        if existing is not None:
            return replay_reply(existing, body.content)
        rows = await chat_history.recent_turns(session, room.id, 4)
        messages = []
        for row in reversed(rows):
            exchange = unpack_exchange(row)
            messages.extend([ChatMessage(role="user", content=exchange.content),
                             ChatMessage(role="assistant", content=exchange.reply)])
        conversation_id = room.id
        await session.commit()

    messages.append(ChatMessage(role="user", content=body.content))
    reply = await reply_to_messages(messages, subject, body.share_study_alerts)
    try:
        exchange = SavedExchange(content=body.content, **reply.model_dump())
        encrypted = crypto.encrypt(exchange.model_dump_json())
        async with get_sessionmaker()() as session:
            room = await session.get(ChatConversation, conversation_id, with_for_update=True)
            if room is None or room.generation != body.generation or not await session_still_valid(session, subject):
                return TurnReply(**reply.model_dump(), saved=False)
            existing = await chat_history.previous_turn(session, room.id, body.client_id)
            if existing is not None:
                return replay_reply(existing, body.content)
            session.add(ChatTurn(conversation_id=room.id, client_id=body.client_id, payload_enc=encrypted))
            await session.commit()
    except (SQLAlchemyError, crypto.IdentityKeyMissing, ValueError):
        log.warning("No se pudo guardar un turno del chat")
        return TurnReply(**reply.model_dump(), saved=False)
    return TurnReply(**reply.model_dump())
