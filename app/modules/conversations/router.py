from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.modules.conversations import repository, service
from app.modules.conversations.schemas import ConversationInput, ConversationView
from app.modules.identity.dependencies import PrincipalDep, SessionDep

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.post("", status_code=201, response_model=ConversationView)
async def create(
    data: ConversationInput, principal: PrincipalDep, session: SessionDep
) -> ConversationView:
    return ConversationView.model_validate(await service.create(session, principal, data.title))


@router.get("", response_model=list[ConversationView])
async def list_conversations(
    principal: PrincipalDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[ConversationView]:
    items = await repository.list_owned(session, principal.user_id, limit, offset)
    return [ConversationView.model_validate(item) for item in items]


@router.get("/{conversation_id}", response_model=ConversationView)
async def get(
    conversation_id: UUID, principal: PrincipalDep, session: SessionDep
) -> ConversationView:
    return ConversationView.model_validate(
        await service.get_owned(session, principal, conversation_id)
    )


@router.patch("/{conversation_id}", response_model=ConversationView)
async def rename(
    conversation_id: UUID, data: ConversationInput, principal: PrincipalDep, session: SessionDep
) -> ConversationView:
    return ConversationView.model_validate(
        await service.rename(session, principal, conversation_id, data.title)
    )
