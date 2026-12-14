from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.imports.schemas import PlanScope, PreviewUnit
from app.modules.publications.plan_review import PlanReview


class PlanReviewView(BaseModel):
    release_id: UUID
    manifest_sha256: str
    scope: PlanScope
    course_rules_verified: Literal[False] = False
    review: PlanReview


class CandidateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    import_job_id: UUID


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["approved", "rejected"]
    scope_confirmed: bool = Field(default=False, strict=True)
    text_confirmed: bool = Field(default=False, strict=True)
    conflicts_resolved: bool = Field(default=False, strict=True)
    note: str = Field(min_length=5, max_length=1000)


class SwitchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    release_id: UUID
    expected_generation: int = Field(ge=0, le=2147483646, strict=True)
    reason: str = Field(min_length=5, max_length=1000)


class ReleaseView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    import_job_id: UUID
    scope_key: str
    version_label: str
    manifest_sha256: str
    scope: PlanScope
    file_sha256: str
    parser_revision: str
    character_count: int
    review_status: Literal["pending", "approved", "rejected"]
    review_note: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime
    artifact_kind: Literal["source_text"] = "source_text"
    course_rules_verified: Literal[False] = False


class PointerView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    scope_key: str
    release_id: UUID | None
    generation: int


class ReleasePreview(BaseModel):
    release_id: UUID
    manifest_sha256: str
    source_import_id: UUID
    parser_revision: str
    total_units: int
    units: list[PreviewUnit]
    artifact_kind: Literal["source_text"] = "source_text"
    course_rules_verified: Literal[False] = False
