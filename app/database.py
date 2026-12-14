import asyncio

from sqlalchemy import MetaData, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import Settings

EXPECTED_SCHEMA_REVISION = "0004_sources"


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class SchemaNotReady(Exception):
    """数据库可连接，但结构版本尚未满足当前应用要求。"""


class Database:
    def __init__(self, settings: Settings) -> None:
        self.engine = create_async_engine(
            settings.database_url.get_secret_value(),
            pool_size=5,
            max_overflow=0,
            pool_timeout=settings.readiness_timeout_seconds,
            pool_pre_ping=True,
            hide_parameters=True,
            connect_args={"connect_timeout": 2, "options": "-c statement_timeout=1500"},
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def probe(self) -> None:
        # A transaction begins implicitly; connection exit rolls it back and returns it to the pool.
        async with self.engine.connect() as connection:
            table = await connection.scalar(text("SELECT to_regclass('public.alembic_version')"))
            if table is None:
                raise SchemaNotReady
            revisions = (
                (await connection.execute(text("SELECT version_num FROM public.alembic_version")))
                .scalars()
                .all()
            )
            if revisions != [EXPECTED_SCHEMA_REVISION]:
                raise SchemaNotReady

    async def close(self) -> None:
        await self.engine.dispose()


def event_loop_factory() -> asyncio.AbstractEventLoop:
    # Psycopg asynchronous connections require a selector loop on Windows.
    import sys

    if sys.platform == "win32":
        return asyncio.SelectorEventLoop()
    return asyncio.new_event_loop()
