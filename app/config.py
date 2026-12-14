from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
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
