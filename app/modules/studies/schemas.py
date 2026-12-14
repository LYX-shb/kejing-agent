from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class StudyRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    course_code: str = Field(pattern=r"^[0-9]{6}$")
    status: Literal["passed", "failed", "in_progress", "unknown"]
    claimed_credits: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=3)


class StudyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_version_id: UUID
    records: list[StudyRecord] = Field(max_length=1000)
    transcript_complete: bool = Field(default=False, strict=True)
    preview: bool = False
