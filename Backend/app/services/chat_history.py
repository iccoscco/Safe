"""Almacenamiento privado de turnos completos del chat, cifrados en reposo."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ChatConversation, ChatTurn


async def conversation(
    session: AsyncSession, *, account_id: UUID | None, participant_id: UUID | None,
    lock: bool = False,
) -> ChatConversation:
    owner = ({"account_id": account_id} if account_id is not None else {"participant_id": participant_id})
    query = select(ChatConversation).filter_by(**owner)
    if lock:
        query = query.with_for_update()
    current = await session.scalar(query)
    if current is None:
        await session.execute(insert(ChatConversation).values(**owner).on_conflict_do_nothing())
        current = (await session.scalars(query)).one()
    return current


async def recent_turns(session: AsyncSession, conversation_id: UUID, limit: int,
                       before: int | None = None) -> list[ChatTurn]:
    query = select(ChatTurn).where(ChatTurn.conversation_id == conversation_id)
    if before is not None:
        query = query.where(ChatTurn.id < before)
    return list((await session.scalars(query.order_by(ChatTurn.id.desc()).limit(limit))).all())


async def previous_turn(session: AsyncSession, conversation_id: UUID, client_id: UUID) -> ChatTurn | None:
    return await session.scalar(select(ChatTurn).where(
        ChatTurn.conversation_id == conversation_id, ChatTurn.client_id == client_id,
    ))
