from alembic import context
from sqlalchemy import create_engine, pool

from app.config import load_settings
from app.database import Base
from app.modules.assistant import models as assistant_models  # noqa: F401
from app.modules.conversations import models as conversation_models  # noqa: F401
from app.modules.identity import models as identity_models  # noqa: F401
from app.modules.imports import models as import_models  # noqa: F401
from app.modules.publications import models as publication_models  # noqa: F401
from app.modules.publications import rule_models  # noqa: F401
from app.modules.studies import models as study_models  # noqa: F401

config = context.config
target_metadata = Base.metadata


def include_object(
    obj: object, name: str | None, object_type: str, reflected: bool, compare_to: object | None
) -> bool:
    # Explicit public schema and default-schema reflection can otherwise expose Alembic's
    # own version table as a removed application table during autogeneration/check.
    return not (object_type == "table" and name == "alembic_version")


def run_migrations() -> None:
    settings = load_settings()
    # Passing the URL directly avoids ConfigParser '%' interpolation of encoded passwords.
    url = settings.database_url.get_secret_value()
    if context.is_offline_mode():
        context.configure(
            url=url,
            target_metadata=target_metadata,
            literal_binds=True,
            version_table_schema="public",
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    with create_engine(url, poolclass=pool.NullPool, hide_parameters=True).connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table_schema="public",
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
