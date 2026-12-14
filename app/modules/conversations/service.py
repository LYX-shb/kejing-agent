from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.conversations import repository
from app.modules.conversations.models import Conversation
from app.modules.identity.repository import record_audit
from app.modules.identity.service import Principal


async def create(session: AsyncSession, principal: Principal, title: str) -> Conversation:
    conversation = Conversation(id=uuid4(), owner_id=principal.user_id, title=title)
    session.add(conversation)
    await session.flush()
    record_audit(
        session,
        actor_id=principal.user_id,
        action="conversation.create",
        resource_id=conversation.id,
    )
    # Business record and audit are committed together; a failure rolls both back on close.
    await session.commit()
    return conversation


async def get_owned(
    session: AsyncSession, principal: Principal, conversation_id: UUID
) -> Conversation:
    result = await repository.find_owned(session, conversation_id, principal.user_id)
    if result is None:
        raise HTTPException(404)
    return result


async def rename(
    session: AsyncSession, principal: Principal, conversation_id: UUID, title: str
) -> Conversation:
    result = await repository.rename_owned(session, conversation_id, principal.user_id, title)
    if result is None:
        raise HTTPException(404)
    record_audit(
        session,
        actor_id=principal.user_id,
        action="conversation.rename",
        resource_id=conversation_id,
    )
    await session.commit()
    return result
