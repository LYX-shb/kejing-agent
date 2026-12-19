from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    database_url: SecretStr
    readiness_timeout_seconds: float = Field(default=2.0, ge=0.05, le=10)
    auth_session_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    import_storage_dir: Path = PROJECT_ROOT / ".local" / "imports"
    llm_base_url: str | None = None
    llm_model: str | None = Field(default=None, max_length=120)
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=15, ge=1, le=60)
    agent_timeout_seconds: float = Field(default=45, ge=5, le=180)
    agent_max_steps: int = Field(default=4, ge=1, le=8)
    agent_max_tools: int = Field(default=6, ge=1, le=12)
    agent_token_budget: int = Field(default=16000, ge=1, le=200000)
    frontend_dir: Path = PROJECT_ROOT / "frontend" / "dist"

    @field_validator("llm_base_url")
    @classmethod
    def valid_model_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        parsed = urlsplit(value)
        local = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
        if (
            parsed.scheme not in {"https", "http"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or (parsed.scheme == "http" and not local)
        ):
            raise ValueError("Use HTTPS for a remote model service")
        return value.rstrip("/")

    @model_validator(mode="after")
    def model_pair(self):
        if bool(self.llm_base_url) != bool(self.llm_model):
            raise ValueError("Configure LLM_BASE_URL and LLM_MODEL together")
        return self

    @property
    def llm_available(self) -> bool:
        return bool(
            self.llm_base_url
            and self.llm_model
            and (
                self.llm_api_key
                or urlsplit(self.llm_base_url).hostname in {"localhost", "127.0.0.1", "::1"}
            )
        )

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
            valid = (
                url.drivername == "postgresql+psycopg"
                and bool(url.host and url.database and url.username and url.password)
                and url.password != "CHANGE_ME"
                and not url.query
            )
            _ = url.port  # Validate the port without opening a connection.
        except (ArgumentError, ValueError):
            valid = False
        if not valid:
            raise ValueError("Use a complete postgresql+psycopg URL without query options")
        return value


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        fields = sorted({str(error["loc"][0]) for error in exc.errors()})
        # Never interpolate errors(), raw environment values, or the original exception.
        raise RuntimeError("Invalid configuration fields: " + ", ".join(fields)) from None
