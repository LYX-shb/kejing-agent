from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.repository import record_audit
from app.modules.identity.service import Principal
from app.modules.publications import service as sources
from app.modules.publications.models import SourceRelease
from app.modules.publications.rule_models import RuleEvent, RulePointer, RuleVersion
from app.modules.publications.rule_schemas import RuleReviewInput, RuleSwitchInput
from app.modules.publications.rules import RulesView, build_rules


async def checked(session: AsyncSession, identifier: UUID) -> tuple[RuleVersion, RulesView]:
    row = await session.get(RuleVersion, identifier)
    if row is None:
        raise HTTPException(404)
    if sources.digest_json(row.payload) != row.content_sha256:
        raise HTTPException(409)
    try:
        content = RulesView.model_validate(row.payload)
    except ValidationError:
        raise HTTPException(409) from None
    source = await sources.get_release(session, row.source_release_id)
    if (
        content.release_id != source.id
        or content.scope.model_dump() != source.scope
        or content.manifest_sha256 != source.manifest_sha256
        or content.rules_revision != row.rules_revision
        or sources.scope_key(content.scope) != row.scope_key
        or not sources.valid_units(source.units, source.character_count)
        or sources.snapshot_manifest(
            source.scope,
            source.file_sha256,
            source.parser_revision,
            source.units,
            source.character_count,
        )
        != source.manifest_sha256
    ):
        raise HTTPException(409)
    return row, content


async def build(session: AsyncSession, principal: Principal, source_id: UUID) -> RuleVersion:
    inspected = await sources.inspect_plan(session, source_id)
    content = build_rules(source_id, inspected.manifest_sha256, inspected.scope, inspected.review)
    payload = content.model_dump(mode="json")
    digest = sources.digest_json(payload)
    key = sources.scope_key(inspected.scope)
    await session.execute(
        insert(RulePointer)
        .values(scope_key=key)
        .on_conflict_do_nothing(index_elements=["scope_key"])
    )
    await session.scalar(select(RulePointer).where(RulePointer.scope_key == key).with_for_update())
    existing = await session.scalar(
        select(RuleVersion).where(
            RuleVersion.source_release_id == source_id,
            RuleVersion.rules_revision == content.rules_revision,
        )
    )
    if existing:
        if existing.content_sha256 != digest or existing.payload != payload:
            raise HTTPException(409)
        return existing
    row = RuleVersion(
        source_release_id=source_id,
        scope_key=key,
        rules_revision=content.rules_revision,
        content_sha256=digest,
        payload=payload,
        created_by=principal.user_id,
    )
    session.add(row)
    await session.flush()
    record_audit(session, actor_id=principal.user_id, action="rules.build", resource_id=row.id)
    await session.commit()
    return row


async def review(
    session: AsyncSession, principal: Principal, identifier: UUID, data: RuleReviewInput
) -> RuleVersion:
    await session.scalar(select(RuleVersion).where(RuleVersion.id == identifier).with_for_update())
    row, content = await checked(session, identifier)
    if row.review_status != "pending":
        raise HTTPException(409)
    if data.decision == "approved":
        source = await session.get(SourceRelease, row.source_release_id)
        if source.review_status != "approved" or content.blocking_issues:
            raise HTTPException(409)
        if not data.structure_confirmed or not data.limitations_acknowledged:
            raise HTTPException(422)
    now = await session.scalar(select(func.clock_timestamp()))
    row.review_status, row.review_note = data.decision, data.note
    row.reviewed_by, row.reviewed_at = principal.user_id, now
    record_audit(session, actor_id=principal.user_id, action="rules.review", resource_id=row.id)
    await session.commit()
    return row


async def switch(
    session: AsyncSession, principal: Principal, key: str, data: RuleSwitchInput, *, rollback: bool
) -> RulePointer:
    pointer = await session.scalar(
        select(RulePointer).where(RulePointer.scope_key == key).with_for_update()
    )
    if pointer is None:
        raise HTTPException(404)
    if pointer.generation != data.expected_generation:
        raise HTTPException(409)
    row, content = await checked(session, data.rule_version_id)
    source = await session.get(SourceRelease, row.source_release_id)
    if (
        row.scope_key != key
        or row.review_status != "approved"
        or source.review_status != "approved"
        or content.blocking_issues
        or pointer.rule_version_id == row.id
    ):
        raise HTTPException(409)
    if rollback and not await session.scalar(
        select(RuleEvent.id)
        .where(RuleEvent.scope_key == key, RuleEvent.rule_version_id == row.id)
        .limit(1)
    ):
        raise HTTPException(409)
    old_id = pointer.rule_version_id
    pointer.rule_version_id, pointer.generation = row.id, pointer.generation + 1
    action = "rollback" if rollback else "activate"
    session.add(
        RuleEvent(
            scope_key=key,
            generation=pointer.generation,
            rule_version_id=row.id,
            previous_rule_version_id=old_id,
            action=action,
            reason=data.reason,
            actor_id=principal.user_id,
        )
    )
    record_audit(session, actor_id=principal.user_id, action="rules." + action, resource_id=row.id)
    await session.commit()
    return pointer
