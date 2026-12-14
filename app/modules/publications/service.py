import copy
import hashlib
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.repository import record_audit
from app.modules.identity.service import Principal
from app.modules.imports.models import ImportJob, ImportResult
from app.modules.imports.parser import MAX_CHARACTERS, MAX_UNIT_CHARACTERS, MAX_UNITS, PDF_REVISION
from app.modules.imports.schemas import PlanScope
from app.modules.publications.models import PublicationEvent, PublicationPointer, SourceRelease
from app.modules.publications.plan_review import ReviewError, review_plan
from app.modules.publications.schemas import PlanReviewView, ReviewInput, SwitchInput


def digest_json(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def scope_key(scope: PlanScope) -> str:
    return digest_json(scope.model_dump(include={"school", "college", "major", "admission_year"}))


def snapshot_manifest(
    scope: dict, file_digest: str, parser_revision: str, units: list, characters: int
) -> str:
    return digest_json(
        {
            "kind": "source_text-v1",
            "scope": scope,
            "file_sha256": file_digest,
            "parser_revision": parser_revision,
            "units": units,
            "character_count": characters,
        }
    )


def valid_units(units: list, characters: int) -> bool:
    if not isinstance(units, list) or not 1 <= len(units) <= MAX_UNITS:
        return False
    if not 1 <= characters <= MAX_CHARACTERS:
        return False
    for unit in units:
        if (
            not isinstance(unit, dict)
            or set(unit) != {"locator", "text"}
            or not isinstance(unit["locator"], str)
            or not unit["locator"].strip()
            or not isinstance(unit["text"], str)
            or not 1 <= len(unit["text"]) <= MAX_UNIT_CHARACTERS
        ):
            return False
    return sum(len(unit["text"]) for unit in units) == characters


async def get_release(session: AsyncSession, release_id: UUID) -> SourceRelease:
    release = await session.get(SourceRelease, release_id)
    if release is None:
        raise HTTPException(404)
    return release


async def inspect_plan(session: AsyncSession, release_id: UUID) -> PlanReviewView:
    release = await get_release(session, release_id)
    if release.parser_revision != PDF_REVISION or not valid_units(
        release.units, release.character_count
    ):
        raise HTTPException(409)
    if (
        snapshot_manifest(
            release.scope,
            release.file_sha256,
            release.parser_revision,
            release.units,
            release.character_count,
        )
        != release.manifest_sha256
    ):
        raise HTTPException(409)
    scope = PlanScope.model_validate(release.scope)
    try:
        report = review_plan(release.units, scope.major, scope.admission_year)
    except ReviewError:
        raise HTTPException(409) from None
    return PlanReviewView(
        release_id=release.id, manifest_sha256=release.manifest_sha256, scope=scope, review=report
    )


async def create_candidate(
    session: AsyncSession, principal: Principal, import_job_id: UUID
) -> SourceRelease:
    job = await session.get(ImportJob, import_job_id)
    result = await session.get(ImportResult, import_job_id)
    if job is None:
        raise HTTPException(404)
    if job.status != "succeeded" or result is None:
        raise HTTPException(409)
    if not valid_units(result.units, result.character_count):
        raise HTTPException(409)
    scope = PlanScope.model_validate(job.scope)
    key = scope_key(scope)
    # This stable scope row coordinates candidate label checks and all pointer switches.
    await session.execute(
        insert(PublicationPointer)
        .values(scope_key=key)
        .on_conflict_do_nothing(index_elements=["scope_key"])
    )
    await session.scalar(
        select(PublicationPointer).where(PublicationPointer.scope_key == key).with_for_update()
    )
    existing = await session.scalar(
        select(SourceRelease).where(SourceRelease.import_job_id == import_job_id)
    )
    if existing is not None:
        return existing
    same_label = await session.scalar(
        select(SourceRelease.id).where(
            SourceRelease.scope_key == key, SourceRelease.version_label == scope.source_version
        )
    )
    if same_label is not None:
        raise HTTPException(409)
    release = SourceRelease(
        import_job_id=import_job_id,
        scope_key=key,
        version_label=scope.source_version,
        manifest_sha256=snapshot_manifest(
            job.scope, job.file_sha256, result.parser_revision, result.units, result.character_count
        ),
        scope=copy.deepcopy(job.scope),
        file_sha256=job.file_sha256,
        parser_revision=result.parser_revision,
        units=copy.deepcopy(result.units),
        character_count=result.character_count,
        created_by=principal.user_id,
    )
    session.add(release)
    await session.flush()
    record_audit(
        session, actor_id=principal.user_id, action="release.candidate", resource_id=release.id
    )
    await session.commit()
    return release


async def review(
    session: AsyncSession, principal: Principal, release_id: UUID, data: ReviewInput
) -> SourceRelease:
    release = await session.scalar(
        select(SourceRelease).where(SourceRelease.id == release_id).with_for_update()
    )
    if release is None:
        raise HTTPException(404)
    if release.review_status != "pending":
        raise HTTPException(409)
    if data.decision == "approved" and not (
        data.scope_confirmed and data.text_confirmed and data.conflicts_resolved
    ):
        raise HTTPException(422)
    if (
        data.decision == "approved"
        and snapshot_manifest(
            release.scope,
            release.file_sha256,
            release.parser_revision,
            release.units,
            release.character_count,
        )
        != release.manifest_sha256
    ):
        raise HTTPException(409)
    reviewed_at = await session.scalar(select(func.clock_timestamp()))
    release.review_status = data.decision
    release.review_note = data.note
    release.reviewed_by = principal.user_id
    release.reviewed_at = reviewed_at
    record_audit(
        session, actor_id=principal.user_id, action="release.review", resource_id=release.id
    )
    await session.commit()
    return release


async def switch(
    session: AsyncSession, principal: Principal, key: str, data: SwitchInput, *, rollback: bool
) -> PublicationPointer:
    pointer = await session.scalar(
        select(PublicationPointer).where(PublicationPointer.scope_key == key).with_for_update()
    )
    if pointer is None:
        raise HTTPException(404)
    if pointer.generation != data.expected_generation:
        raise HTTPException(409)
    release = await get_release(session, data.release_id)
    if release.scope_key != key or release.review_status != "approved":
        raise HTTPException(409)
    actual_manifest = snapshot_manifest(
        release.scope,
        release.file_sha256,
        release.parser_revision,
        release.units,
        release.character_count,
    )
    if actual_manifest != release.manifest_sha256 or not valid_units(
        release.units, release.character_count
    ):
        raise HTTPException(409)
    if pointer.release_id == release.id:
        raise HTTPException(409)
    if rollback:
        previous = await session.scalar(
            select(PublicationEvent.id)
            .where(PublicationEvent.scope_key == key, PublicationEvent.release_id == release.id)
            .limit(1)
        )
        if previous is None:
            raise HTTPException(409)
    old_id = pointer.release_id
    pointer.release_id = release.id
    pointer.generation += 1
    action = "rollback" if rollback else "publish"
    session.add(
        PublicationEvent(
            scope_key=key,
            generation=pointer.generation,
            release_id=release.id,
            previous_release_id=old_id,
            action=action,
            reason=data.reason,
            actor_id=principal.user_id,
        )
    )
    record_audit(
        session, actor_id=principal.user_id, action="release." + action, resource_id=release.id
    )
    await session.commit()
    return pointer
