from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=2000)
    rule_version_ids: list[UUID] = Field(default_factory=list, max_length=4)
    conversation_id: UUID | None = None
    study_snapshot_id: UUID | None = None
    preview: bool = False

    @field_validator("rule_version_ids")
    @classmethod
    def distinct_plans(cls, value: list[UUID]) -> list[UUID]:
        if len(value) != len(set(value)):
            raise ValueError("Select distinct versions")
        return value


class SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_version_id: UUID
    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=4, ge=1, le=8, strict=True)


class CompareArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_version_ids: list[UUID] = Field(min_length=2, max_length=4)


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FinalAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(min_length=1, max_length=8000)
    citation_ids: list[str] = Field(default_factory=list, max_length=12)
