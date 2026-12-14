from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

FileKind = Literal["pdf", "docx", "txt", "md"]


class PlanScope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    school: str = Field(min_length=1, max_length=120)
    college: str = Field(min_length=1, max_length=120)
    major: str = Field(min_length=1, max_length=120)
    admission_year: int = Field(ge=2000, le=2100, strict=True)
    source_version: str = Field(min_length=1, max_length=120)
    source: str = Field(min_length=1, max_length=500)

    @field_validator("school", "college", "major", "source_version", "source")
    @classmethod
    def reject_controls(cls, value: str) -> str:
        if any(ord(char) < 32 for char in value):
            raise ValueError("Control characters are not supported")
        return value


class JobView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    file_sha256: str
    file_kind: FileKind
    byte_count: int
    scope: PlanScope
    status: Literal["queued", "running", "succeeded", "failed"]
    attempts: int
    error_code: str | None
    created_at: datetime

    @computed_field
    @property
    def error_message(self) -> str | None:
        if self.error_code is None:
            return None
        return {
            "invalid_file": "文件损坏、编码或格式不符合要求，请核对原文件。",
            "invalid_text": "文本含不支持的控制字符，请使用UTF-8文本。",
            "empty_document": "未提取到有效文字，请核对文件。",
            "encrypted_pdf": "暂不支持加密PDF，请提供可读取的原文件。",
            "pdf_page_needs_review": "存在无法提取文字的页面，需核对或先完成OCR。",
            "pdf_layout_needs_review": "执行计划的表格排版不符合已核对的格式，请核对原文件。",
            "page_limit": "PDF页数超过本次处理上限。",
            "text_limit": "文字总量超过本次处理上限，未截断为成功结果。",
            "unit_limit": "原文单元数量超过本次处理上限。",
            "docx_size_limit": "DOCX解压内容超过处理上限。",
            "parse_timeout": "解析超过时间限制，可检查文件后重试。",
            "source_integrity_error": "原文件与提交时的校验值不一致，请检查存储。",
            "source_unavailable": "原文件暂时无法读取，请检查共享存储。",
            "attempt_limit": "已达到三次处理上限，需要人工检查。",
        }.get(self.error_code, "解析未完成，需要检查任务记录。")


class PreviewUnit(BaseModel):
    locator: str
    text: str


class PreviewView(BaseModel):
    job_id: UUID
    parser_revision: str
    character_count: int
    total_units: int
    units: list[PreviewUnit]
