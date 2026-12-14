from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.publications.rules import RulesView


class RuleBuildInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_release_id: UUID


class RuleReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["approved", "rejected"]
    structure_confirmed: bool = Field(default=False, strict=True)
    limitations_acknowledged: bool = Field(default=False, strict=True)
    note: str = Field(min_length=5, max_length=1000)


class RuleSwitchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    rule_version_id: UUID
    expected_generation: int = Field(ge=0, le=2147483646, strict=True)
    reason: str = Field(min_length=5, max_length=1000)


class RuleVersionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    source_release_id: UUID
    scope_key: str
    rules_revision: str
    content_sha256: str
    review_status: Literal["pending", "approved", "rejected"]
    review_note: str | None
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    created_at: datetime
    approval_scope: Literal["structural_rules"] = "structural_rules"
    ready_for_student_progress: Literal[False] = False


class RuleContentView(BaseModel):
    version: RuleVersionView
    content: RulesView


class RulePointerView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    scope_key: str
    rule_version_id: UUID | None
    generation: int
