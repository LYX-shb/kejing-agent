import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, Settings
from app.database import EXPECTED_SCHEMA_REVISION, event_loop_factory
from app.main import create_app
from app.modules.assistant.models import ChatRun
from app.modules.identity.models import AuditEvent, AuthSession, User
from app.modules.identity.security import hash_password, token_digest
from app.modules.imports.models import ImportJob, ImportResult
from app.modules.publications.models import PublicationEvent, PublicationPointer, SourceRelease
from app.modules.publications.rule_models import RuleEvent, RulePointer, RuleVersion
from app.modules.studies.models import StudySnapshot


@pytest.fixture(scope="session")
def database_url():
    raw = os.environ.get("TEST_DATABASE_URL")
    if not raw:
        pytest.skip("TEST_DATABASE_URL not set; real PostgreSQL integration not executed")
    url = make_url(raw)
    if not url.database or not url.database.startswith("academic_agent_test"):
        pytest.fail("Refusing integration mutations outside an academic_agent_test* database")
    return raw


@pytest.fixture(scope="session")
def migrated_database(database_url):
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = database_url
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    try:
        engine = create_engine(database_url)
        try:
            with engine.connect() as connection:
                assert inspect(connection).get_table_names(schema="public") == [], "Use a clean DB"
            command.upgrade(config, "0001_baseline")
            command.upgrade(config, "head")
            with engine.connect() as connection:
                assert connection.scalar(
                    text("SELECT version_num FROM public.alembic_version")
                ) == (EXPECTED_SCHEMA_REVISION)
        finally:
            engine.dispose()
        yield config
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous


@pytest.fixture(scope="module")
def publication_password():
    return hash_password("synthetic-publication-password")


@pytest.fixture
def publications(database_url, migrated_database, tmp_path, publication_password):
    engine = create_engine(database_url, hide_parameters=True)
    tokens, users, job_ids, keys = {}, {}, [], []
    with Session(engine) as session, session.begin():
        for role in ("admin", "member"):
            user = User(
                id=uuid4(),
                username="release_" + uuid4().hex[:20],
                role=role,
                password_hash=publication_password,
            )
            session.add(user)
            session.flush()
            token = secrets.token_urlsafe(32)
            session.add(
                AuthSession(
                    user_id=user.id,
                    token_hash=token_digest(token),
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
            tokens[role], users[role] = token, user.id
    scope = {
        "school": "合成学校" + uuid4().hex[:10],
        "college": "合成学院",
        "major": "合成专业",
        "admission_year": 2024,
        "source_version": "synthetic-v1",
        "source": "合成fixture，非正式培养方案",
    }

    def seed(
        *,
        version="synthetic-v1",
        text="合成课程A，3学分",
        status="succeeded",
        major=None,
        malformed=False,
    ):
        current = {**scope, "source_version": version}
        if major:
            current["major"] = major
        identifier = uuid4()
        digest = hashlib.sha256(text.encode()).hexdigest()
        with Session(engine) as session, session.begin():
            actors = select(AuthSession.user_id).where(
                AuthSession.token_hash.in_([token_digest(token) for token in tokens.values()])
            )
            session.execute(delete(ChatRun).where(ChatRun.owner_id.in_(actors)))
            session.add(
                ImportJob(
                    id=identifier,
                    fingerprint=uuid4().hex + uuid4().hex,
                    file_sha256=digest,
                    file_kind="txt",
                    byte_count=len(text.encode()),
                    scope=current,
                    created_by=users["admin"],
                    status=status,
                )
            )
            session.flush()
            if status == "succeeded":
                session.add(
                    ImportResult(
                        job_id=identifier,
                        parser_revision="text-v1",
                        units=[{"locator": "line:1", "text": text}],
                        character_count=len(text) + int(malformed),
                    )
                )
        job_ids.append(identifier)
        return str(identifier)

    app = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            database_url=database_url,
            import_storage_dir=tmp_path,
        )
    )
    try:
        with TestClient(app, backend_options={"loop_factory": event_loop_factory}) as client:
            yield {
                "client": client,
                "engine": engine,
                "tokens": tokens,
                "seed": seed,
                "job_ids": job_ids,
                "keys": keys,
            }
    finally:
        # Delete only this fixture's objects, in FK order; never depend on test discovery order.
        with Session(engine) as session, session.begin():
            release_ids = select(SourceRelease.id).where(SourceRelease.import_job_id.in_(job_ids))
            scope_keys = (
                list(
                    session.scalars(
                        select(SourceRelease.scope_key).where(
                            SourceRelease.import_job_id.in_(job_ids)
                        )
                    )
                )
                + keys
            )
            session.execute(
                delete(PublicationEvent).where(PublicationEvent.scope_key.in_(scope_keys))
            )
            rule_ids = select(RuleVersion.id).where(RuleVersion.source_release_id.in_(release_ids))
            session.execute(delete(RuleEvent).where(RuleEvent.rule_version_id.in_(rule_ids)))
            session.execute(delete(RulePointer).where(RulePointer.scope_key.in_(scope_keys)))
            session.execute(delete(AuditEvent).where(AuditEvent.resource_id.in_(rule_ids)))
            session.execute(
                delete(StudySnapshot).where(StudySnapshot.rule_version_id.in_(rule_ids))
            )
            session.execute(
                delete(RuleVersion).where(RuleVersion.source_release_id.in_(release_ids))
            )
            session.execute(
                delete(PublicationPointer).where(PublicationPointer.scope_key.in_(scope_keys))
            )
            session.execute(delete(AuditEvent).where(AuditEvent.resource_id.in_(release_ids)))
            session.execute(delete(SourceRelease).where(SourceRelease.import_job_id.in_(job_ids)))
            session.execute(delete(ImportResult).where(ImportResult.job_id.in_(job_ids)))
            session.execute(delete(ImportJob).where(ImportJob.id.in_(job_ids)))
        engine.dispose()
