import json
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, Settings
from app.database import event_loop_factory
from app.main import create_app
from app.modules.conversations.models import Conversation
from app.modules.identity.models import AuthSession, User
from app.modules.identity.schemas import AccountInput
from app.modules.identity.security import hash_password, token_digest

pytestmark = pytest.mark.integration
PASSWORD = "integration-only-password-123"


@pytest.fixture(scope="module")
def password_hash():
    return hash_password(PASSWORD)


@pytest.fixture
def accounts(database_url, migrated_database, password_hash):
    engine = create_engine(database_url)
    try:
        with Session(engine, expire_on_commit=False) as session:
            users = [
                User(
                    username=f"test_{role}_{uuid4().hex[:12]}",
                    password_hash=password_hash,
                    role="admin" if role == "admin" else "member",
                )
                for role in ("a", "b", "admin")
            ]
            session.add_all(users)
            session.commit()
        yield {"a": users[0], "b": users[1], "admin": users[2], "engine": engine}
    finally:
        engine.dispose()


@pytest.fixture
def identity_client(database_url, accounts):
    app = create_app(Settings(_env_file=None, app_env="test", database_url=database_url))
    with TestClient(app, backend_options={"loop_factory": event_loop_factory}) as client:
        yield client


def login(client, user, password=PASSWORD):
    response = client.post(
        "/api/auth/login", json={"username": user.username, "password": password}
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_real_login_stores_only_token_hash(identity_client, accounts, log_output):
    token = login(identity_client, accounts["a"])
    response = identity_client.get("/api/auth/me", headers=headers(token))
    assert response.status_code == 200
    assert response.json() == {
        "id": str(accounts["a"].id),
        "username": accounts["a"].username,
        "role": "member",
    }
    assert "password_hash" not in response.text
    with Session(accounts["engine"]) as session:
        stored = session.scalar(select(AuthSession).where(AuthSession.user_id == accounts["a"].id))
        assert stored.token_hash == token_digest(token)
        assert stored.token_hash != token
        assert session.get(User, accounts["a"].id).password_hash.startswith("$argon2id$")
    assert token not in log_output.getvalue()
    assert PASSWORD not in log_output.getvalue()


def test_wrong_and_unknown_login_are_indistinguishable(identity_client, accounts):
    known = identity_client.post(
        "/api/auth/login",
        json={"username": accounts["a"].username, "password": "wrong-test-password"},
    )
    unknown = identity_client.post(
        "/api/auth/login",
        json={"username": "missing_" + uuid4().hex, "password": "wrong-test-password"},
    )
    assert known.status_code == unknown.status_code == 401
    assert known.json()["error"] == unknown.json()["error"]
    with Session(accounts["engine"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuthSession)
                .where(AuthSession.user_id == accounts["a"].id)
            )
            == 0
        )


@pytest.mark.parametrize("state", ["expired", "revoked", "disabled", "forged"])
def test_invalid_session_states(identity_client, accounts, state):
    token = login(identity_client, accounts["a"])
    with Session(accounts["engine"]) as session:
        if state == "expired":
            session.execute(
                update(AuthSession)
                .where(AuthSession.user_id == accounts["a"].id)
                .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
        elif state == "revoked":
            session.execute(
                update(AuthSession)
                .where(AuthSession.user_id == accounts["a"].id)
                .values(revoked_at=datetime.now(UTC))
            )
        elif state == "disabled":
            session.execute(update(User).where(User.id == accounts["a"].id).values(is_active=False))
        else:
            token = "z" * 43
        session.commit()
    response = identity_client.get("/api/auth/me", headers=headers(token))
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_disabled_account_cannot_log_in_again(identity_client, accounts):
    with Session(accounts["engine"]) as session:
        session.execute(update(User).where(User.id == accounts["a"].id).values(is_active=False))
        session.commit()

    response = identity_client.post(
        "/api/auth/login",
        json={"username": accounts["a"].username, "password": PASSWORD},
    )

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert "access_token" not in response.text
    with Session(accounts["engine"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuthSession)
                .where(AuthSession.user_id == accounts["a"].id)
            )
            == 0
        )


def test_logout_revokes_current_token_only(identity_client, accounts):
    first = login(identity_client, accounts["a"])
    second = login(identity_client, accounts["a"])
    assert first != second
    assert identity_client.post("/api/auth/logout", headers=headers(first)).status_code == 204
    assert identity_client.get("/api/auth/me", headers=headers(first)).status_code == 401
    assert identity_client.get("/api/auth/me", headers=headers(second)).status_code == 200


def test_owner_filter_read_write_list_and_header_forgery(identity_client, accounts):
    a = headers(login(identity_client, accounts["a"]))
    b = headers(login(identity_client, accounts["b"]))
    created = identity_client.post(
        "/api/conversations", headers=a, json={"title": "A private title"}
    )
    assert created.status_code == 201
    resource = "/api/conversations/" + created.json()["id"]
    assert identity_client.get(resource, headers=a).status_code == 200
    b.update(
        {"X-User-ID": str(accounts["a"].id), "X-Role": "admin", "X-Request-ID": "forged-owner"}
    )
    assert identity_client.get(resource, headers=b).status_code == 404
    assert identity_client.patch(resource, headers=b, json={"title": "hijacked"}).status_code == 404
    assert identity_client.get("/api/conversations/" + str(uuid4()), headers=b).status_code == 404
    assert identity_client.get("/api/conversations", headers=b).json() == []
    assert len(identity_client.get("/api/conversations", headers=a).json()) == 1
    assert identity_client.get(resource, headers=a).json()["title"] == "A private title"
    with Session(accounts["engine"]) as session:
        stored = session.get(Conversation, created.json()["id"])
        assert stored.owner_id == accounts["a"].id
        assert stored.title == "A private title"


def test_rename_rejects_owner_change_and_preserves_database_state(identity_client, accounts):
    a = headers(login(identity_client, accounts["a"]))
    created = identity_client.post(
        "/api/conversations", headers=a, json={"title": "original title"}
    )
    conversation_id = created.json()["id"]

    response = identity_client.patch(
        f"/api/conversations/{conversation_id}",
        headers=a,
        json={"title": "attempted change", "owner_id": str(accounts["b"].id)},
    )

    assert response.status_code == 422
    with Session(accounts["engine"]) as session:
        stored = session.get(Conversation, conversation_id)
        assert stored.title == "original title"
        assert stored.owner_id == accounts["a"].id


def test_parallel_users_keep_owned_data_isolated(identity_client, accounts):
    auth = {key: headers(login(identity_client, accounts[key])) for key in ("a", "b")}

    def use(key):
        response = identity_client.post(
            "/api/conversations", headers=auth[key], json={"title": key}
        )
        assert response.status_code == 201
        return identity_client.get("/api/conversations", headers=auth[key]).json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = list(pool.map(use, ["a", "b"]))
    assert [item["title"] for item in a] == ["a"]
    assert [item["title"] for item in b] == ["b"]
    assert a[0]["id"] != b[0]["id"]


def test_admin_scope_and_dynamic_demotion(identity_client, accounts):
    member = headers(login(identity_client, accounts["a"]))
    admin = headers(login(identity_client, accounts["admin"]))
    assert identity_client.get("/api/admin/audit-events", headers=member).status_code == 403
    assert identity_client.get("/api/admin/audit-events", headers=admin).status_code == 200
    created = identity_client.post("/api/conversations", headers=member, json={"title": "private"})
    assert (
        identity_client.get("/api/conversations/" + created.json()["id"], headers=admin).status_code
        == 404
    )
    with Session(accounts["engine"]) as session:
        session.execute(update(User).where(User.id == accounts["admin"].id).values(role="member"))
        session.commit()
    assert identity_client.get("/api/admin/audit-events", headers=admin).status_code == 403


def test_audit_matches_request_without_private_content(identity_client, accounts):
    member = headers(login(identity_client, accounts["a"]))
    member["X-Request-ID"] = "audit-create-example"
    created = identity_client.post(
        "/api/conversations", headers=member, json={"title": "private-course-question"}
    )
    admin = headers(login(identity_client, accounts["admin"]))
    response = identity_client.get("/api/admin/audit-events?limit=100", headers=admin)
    matching = [item for item in response.json() if item["request_id"] == "audit-create-example"]
    assert len(matching) == 1
    assert matching[0]["resource_id"] == created.json()["id"]
    assert matching[0]["actor_id"] == str(accounts["a"].id)
    assert matching[0]["action"] == "conversation.create"
    assert "private-course-question" not in response.text
    assert PASSWORD not in response.text
    assert "token_hash" not in response.text


@pytest.mark.parametrize("operation", ["create", "rename"])
def test_audit_failure_rolls_back_business_write(identity_client, accounts, monkeypatch, operation):
    from app.modules.conversations import service

    member = headers(login(identity_client, accounts["a"]))
    resource = None
    if operation == "rename":
        created = identity_client.post(
            "/api/conversations", headers=member, json={"title": "original"}
        )
        resource = created.json()["id"]

    def fail(*args, **kwargs):
        raise RuntimeError("injected audit storage failure")

    monkeypatch.setattr(service, "record_audit", fail)
    if operation == "create":
        result = identity_client.post(
            "/api/conversations", headers=member, json={"title": "rollback"}
        )
    else:
        result = identity_client.patch(
            "/api/conversations/" + resource, headers=member, json={"title": "rollback"}
        )
    assert result.status_code == 500
    with Session(accounts["engine"]) as session:
        if resource:
            assert session.get(Conversation, resource).title == "original"
        else:
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(Conversation)
                    .where(Conversation.owner_id == accounts["a"].id)
                )
                == 0
            )


def test_invalid_fields_and_pagination(identity_client, accounts):
    member = headers(login(identity_client, accounts["a"]))
    for payload in (
        {"title": "valid", "owner_id": str(accounts["b"].id)},
        {"title": "   "},
        {"title": "x" * 121},
    ):
        assert (
            identity_client.post("/api/conversations", headers=member, json=payload).status_code
            == 422
        )
    assert identity_client.get("/api/conversations?limit=101", headers=member).status_code == 422
    for title in ("first", "second"):
        identity_client.post("/api/conversations", headers=member, json={"title": title})
    assert len(identity_client.get("/api/conversations?limit=1", headers=member).json()) == 1


def test_provision_normalizes_username_and_rejects_duplicate(identity_client, accounts):
    from app.modules.identity.service import provision_account

    account = AccountInput(username="CLI_" + uuid4().hex[:12], password=PASSWORD)

    async def provision():
        async with identity_client.app.state.database.sessions() as session:
            return await provision_account(session, account, "member")

    user = identity_client.portal.call(provision)
    assert user.username == account.username.lower()
    assert user.role == "member"
    with pytest.raises(ValueError, match="username may already exist"):
        identity_client.portal.call(provision)
    assert (
        identity_client.get(
            "/api/auth/me", headers=headers(login(identity_client, user))
        ).status_code
        == 200
    )


def test_username_unique_constraint_handles_competing_inserts(accounts, password_hash):
    username = "race_" + uuid4().hex[:16]
    start = Barrier(2)

    def insert():
        try:
            with Session(accounts["engine"]) as session:
                session.add(User(username=username, password_hash=password_hash, role="member"))
                start.wait(timeout=5)
                session.commit()
            return "created"
        except IntegrityError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: insert(), range(2)))
    assert sorted(outcomes) == ["conflict", "created"]
    with Session(accounts["engine"]) as session:
        assert (
            session.scalar(select(func.count()).select_from(User).where(User.username == username))
            == 1
        )


def test_login_audit_failure_does_not_issue_session(identity_client, accounts, monkeypatch):
    from app.modules.identity import repository

    def fail(*args, **kwargs):
        raise RuntimeError("injected login audit failure")

    monkeypatch.setattr(repository, "record_audit", fail)
    result = identity_client.post(
        "/api/auth/login",
        json={
            "username": accounts["a"].username,
            "password": PASSWORD,
        },
    )
    assert result.status_code == 500
    assert "access_token" not in result.text
    with Session(accounts["engine"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuthSession)
                .where(AuthSession.user_id == accounts["a"].id)
            )
            == 0
        )


def test_rename_owned_conversation_succeeds(identity_client, accounts):
    member = headers(login(identity_client, accounts["a"]))
    response = identity_client.post("/api/conversations", headers=member, json={"title": "before"})
    renamed = identity_client.patch(
        "/api/conversations/" + response.json()["id"], headers=member, json={"title": "after"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "after"
    with Session(accounts["engine"]) as session:
        assert session.get(Conversation, response.json()["id"]).title == "after"


def test_schema_matches_models(database_url, migrated_database):
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.database import Base

    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection)
            assert compare_metadata(context, Base.metadata) == []
    finally:
        engine.dispose()
    command.check(migrated_database)


def test_full_password_slots_reject_without_waiting(identity_client, accounts, monkeypatch):
    from app.modules.identity import security

    started = Barrier(3)
    release = Event()

    def paused_verification(password, hashed):
        started.wait(timeout=5)
        assert release.wait(timeout=5)
        return True

    monkeypatch.setattr(security, "verify_password", paused_verification)

    def attempt():
        return identity_client.post(
            "/api/auth/login",
            json={
                "username": accounts["a"].username,
                "password": PASSWORD,
            },
        )

    with ThreadPoolExecutor(max_workers=3) as workers:
        first, second = workers.submit(attempt), workers.submit(attempt)
        try:
            started.wait(timeout=5)
            third = workers.submit(attempt).result(timeout=1)
            assert third.status_code == 429
            assert third.headers["Retry-After"] == "1"
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 200
        assert second.result(timeout=5).status_code == 200


def test_password_error_releases_slot_and_same_client_can_log_in(
    identity_client, accounts, monkeypatch, log_output
):
    from app.modules.identity import security

    def fail_verification(password, hashed):
        raise RuntimeError("private password verification detail")

    with monkeypatch.context() as patch:
        patch.setattr(security, "verify_password", fail_verification)
        failed = identity_client.post(
            "/api/auth/login",
            json={"username": accounts["a"].username, "password": PASSWORD},
        )

    assert failed.status_code == 500
    assert "access_token" not in failed.text
    assert "private password verification detail" not in failed.text
    assert "private password verification detail" not in log_output.getvalue()
    assert identity_client.app.state.password_limiter.borrowed_tokens == 0
    with Session(accounts["engine"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuthSession)
                .where(AuthSession.user_id == accounts["a"].id)
            )
            == 0
        )

    token = login(identity_client, accounts["a"])
    assert identity_client.get("/api/auth/me", headers=headers(token)).status_code == 200
    assert identity_client.app.state.password_limiter.borrowed_tokens == 0


def test_real_http_process_login_and_owner_boundary(database_url, accounts):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    folder = PROJECT_ROOT / ".local" / "identity-http" / uuid4().hex
    folder.mkdir(parents=True)
    log = folder / "server.log"
    code = (
        "import asyncio,uvicorn; from app.main import create_app; "
        "from app.database import event_loop_factory; "
        f"config=uvicorn.Config(create_app(),host='127.0.0.1',port={port},access_log=False); "
        "runner=asyncio.Runner(loop_factory=event_loop_factory); "
        "runner.run(uvicorn.Server(config).serve())"
    )
    issued = []
    with log.open("w", encoding="utf-8") as output:
        process = subprocess.Popen(
            [sys.executable, "-c", code],
            cwd=PROJECT_ROOT,
            env={**os.environ, "DATABASE_URL": database_url, "APP_ENV": "test", "PYTHONUTF8": "1"},
            stdout=output,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5
            ) as client:
                deadline = time.monotonic() + 15
                while True:
                    assert process.poll() is None, "API process exited; inspect local test log"
                    try:
                        if client.get("/health/ready").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    assert time.monotonic() < deadline, "API startup timed out"
                    time.sleep(0.05)
                a, b = login(client, accounts["a"]), login(client, accounts["b"])
                issued.extend([a, b])
                response = client.post(
                    "/api/conversations", headers=headers(a), json={"title": "real HTTP"}
                )
                assert response.status_code == 201
                assert (
                    client.get(
                        "/api/conversations/" + response.json()["id"], headers=headers(b)
                    ).status_code
                    == 404
                )
                assert client.post("/api/auth/logout", headers=headers(a)).status_code == 204
                assert client.get("/api/auth/me", headers=headers(a)).status_code == 401
        finally:
            process.terminate()
            process.wait(timeout=10)
    captured = log.read_text(encoding="utf-8")
    assert PASSWORD not in captured
    assert all(token not in captured for token in issued)
    assert "http_request" in captured
    (folder / "result.json").write_text(
        json.dumps(
            {"real_http": "passed", "credential_log_scan": "passed", "child_process_stopped": True}
        ),
        encoding="utf-8",
    )
