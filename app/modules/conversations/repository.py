from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.conversations.models import Conversation


async def find_owned(
    session: AsyncSession, conversation_id: UUID, owner_id: UUID
) -> Conversation | None:
    return await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.owner_id == owner_id,
        )
    )


async def rename_owned(
    session: AsyncSession, conversation_id: UUID, owner_id: UUID, title: str
) -> Conversation | None:
    return await session.scalar(
        update(Conversation)
        .where(
            Conversation.id == conversation_id,
            Conversation.owner_id == owner_id,
        )
        .values(title=title)
        .returning(Conversation)
    )


async def list_owned(
    session: AsyncSession, owner_id: UUID, limit: int, offset: int
) -> list[Conversation]:
    return list(
        await session.scalars(
            select(Conversation)
            .where(
                Conversation.owner_id == owner_id,
            )
            .order_by(Conversation.created_at.desc(), Conversation.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
