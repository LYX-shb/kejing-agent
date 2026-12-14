import json
import os
import secrets
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, Settings
from app.database import event_loop_factory
from app.main import create_app
from app.modules.identity.models import AuthSession, User
from app.modules.identity.security import hash_password, token_digest
from app.modules.imports import service, worker
from app.modules.imports.models import ImportJob, ImportReceipt, ImportResult
from app.modules.imports.parser import Extracted

pytestmark = pytest.mark.integration
SCOPE = {
    "school": "合成测试学校",
    "college": "合成测试学院",
    "major": "合成专业A",
    "admission_year": 2024,
    "source_version": "synthetic-v1",
    "source": "合成fixture，不是真实培养方案",
}
RAW = "合成测试资料\n课程A，3学分".encode()


@pytest.fixture(scope="module")
def import_password_hash():
    return hash_password("synthetic-import-only-password")


@pytest.fixture
def imports(database_url, migrated_database, tmp_path, import_password_hash):
    engine = create_engine(database_url, hide_parameters=True)
    with Session(engine) as session, session.begin():
        session.execute(delete(ImportResult))
        session.execute(delete(ImportReceipt))
        session.execute(delete(ImportJob))
        tokens = {}
        for role in ("admin", "member"):
            user = User(
                id=uuid4(),
                username="import_" + uuid4().hex[:20],
                role=role,
                password_hash=import_password_hash,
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
            tokens[role] = token
    settings = Settings(
        _env_file=None, app_env="test", database_url=database_url, import_storage_dir=tmp_path
    )
    app = create_app(settings)
    try:
        with TestClient(app, backend_options={"loop_factory": event_loop_factory}) as client:
            yield {
                "client": client,
                "engine": engine,
                "tokens": tokens,
                "root": tmp_path,
                "url": database_url,
            }
    finally:
        with Session(engine) as session, session.begin():
            session.execute(delete(ImportResult))
            session.execute(delete(ImportReceipt))
            session.execute(delete(ImportJob))
        engine.dispose()


def upload(imports, *, client=None, raw=RAW, kind="txt", key=None, scope=None, role="admin"):
    return (client or imports["client"]).post(
        "/api/admin/imports",
        params={"file_kind": kind, "scope": json.dumps(scope or SCOPE)},
        headers={
            "Authorization": "Bearer " + imports["tokens"][role],
            "Content-Type": "application/octet-stream",
            "Idempotency-Key": key or uuid4().hex,
        },
        content=raw,
    )


def auth(imports, role="admin"):
    return {"Authorization": "Bearer " + imports["tokens"][role]}


def count_jobs(imports):
    with Session(imports["engine"]) as session:
        return session.scalar(select(func.count()).select_from(ImportJob))


def test_import_requires_admin_for_upload_status_preview_and_retry(imports):
    client = imports["client"]
    assert client.post("/api/admin/imports").status_code == 401
    assert upload(imports, role="member").status_code == 403
    identifier = uuid4()
    for method, suffix in (("get", ""), ("get", "/preview"), ("post", "/retry")):
        response = getattr(client, method)(
            f"/api/admin/imports/{identifier}{suffix}", headers=auth(imports, "member")
        )
        assert response.status_code == 403
    assert count_jobs(imports) == 0


def test_scope_validation_and_upload_boundaries(imports, monkeypatch):
    import app.modules.imports.router as routes

    assert upload(imports, raw=b"").status_code == 422
    assert upload(imports, kind="exe").status_code == 422
    assert upload(imports, scope={**SCOPE, "role": "admin"}).status_code == 422
    assert upload(imports, scope={**SCOPE, "admission_year": "2024"}).status_code == 422
    monkeypatch.setattr(routes, "MAX_FILE_BYTES", 10)
    assert upload(imports, raw=b"x" * 11).status_code == 413
    assert count_jobs(imports) == 0
    assert imports["client"].app.state.import_upload_limiter.borrowed_tokens == 0


def test_idempotent_replay_and_conflicting_payload_do_not_create_extra_jobs(imports):
    key = uuid4().hex
    first = upload(imports, key=key)
    again = upload(imports, key=key)
    alias = upload(imports)
    assert first.status_code == again.status_code == alias.status_code == 202
    assert first.json()["id"] == again.json()["id"] == alias.json()["id"]
    assert upload(imports, key=key, raw=b"different source").status_code == 409
    assert upload(imports, key=key, scope={**SCOPE, "major": "different"}).status_code == 409
    assert count_jobs(imports) == 1


def test_concurrent_identical_uploads_converge_to_one_job(imports):
    # Isolate DB idempotency from admission control; the default two-slot limit is
    # exercised deterministically in the separate saturation/recovery test below.
    imports["client"].app.state.import_upload_limiter.total_tokens = 3
    barrier = Barrier(3)

    def send():
        barrier.wait(timeout=5)
        response = upload(imports)
        assert response.status_code == 202
        return response.json()["id"]

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(send) for _ in range(3)]
        identifiers = [future.result(timeout=15) for future in futures]
    assert len(set(identifiers)) == count_jobs(imports) == 1


def test_default_upload_limit_rejects_third_then_recovers_without_duplicate_jobs(
    imports, monkeypatch
):
    import app.modules.imports.router as routes

    limiter = imports["client"].app.state.import_upload_limiter
    assert limiter.total_tokens == 2
    entered, release = Barrier(3), Event()
    original = routes.save_source

    def blocked(*args):
        entered.wait(timeout=5)
        assert release.wait(timeout=10)
        return original(*args)

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=2) as pool:
        patch.setattr(routes, "save_source", blocked)
        futures = [pool.submit(upload, imports) for _ in range(2)]
        try:
            entered.wait(timeout=5)
            rejected = upload(imports)
            assert rejected.status_code == 429
            assert rejected.headers["Retry-After"] == "1"
            assert count_jobs(imports) == 0
        finally:
            release.set()
        responses = [future.result(timeout=15) for future in futures]
    assert all(response.status_code == 202 for response in responses)
    retried = upload(imports)
    assert retried.status_code == 202
    assert {response.json()["id"] for response in responses} == {retried.json()["id"]}
    assert count_jobs(imports) == 1
    assert limiter.borrowed_tokens == 0


def test_same_file_different_major_and_year_do_not_merge(imports):
    identifiers = {
        upload(imports, scope=scope).json()["id"]
        for scope in (SCOPE, {**SCOPE, "major": "合成专业B"}, {**SCOPE, "admission_year": 2025})
    }
    assert len(identifiers) == count_jobs(imports) == 3


def test_failed_submit_rolls_back_job_and_receipt(imports, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("injected audit failure, must not leak")

    monkeypatch.setattr(service, "record_audit", fail)
    response = upload(imports)
    assert response.status_code == 500
    assert "injected" not in response.text
    assert count_jobs(imports) == 0
    with Session(imports["engine"]) as session:
        assert session.scalar(select(func.count()).select_from(ImportReceipt)) == 0


def test_storage_failure_does_not_create_job_and_upload_slot_recovers(imports, monkeypatch):
    import app.modules.imports.router as routes

    original = routes.save_source

    def fail(*args):
        raise OSError("private storage path")

    monkeypatch.setattr(routes, "save_source", fail)
    response = upload(imports)
    assert response.status_code == 503 and "private" not in response.text
    assert count_jobs(imports) == 0
    assert imports["client"].app.state.import_upload_limiter.borrowed_tokens == 0
    monkeypatch.setattr(routes, "save_source", original)
    assert upload(imports).status_code == 202


def test_worker_claim_competition_has_one_winner(imports):
    upload(imports)
    barrier = Barrier(2)

    def claim():
        barrier.wait(timeout=5)
        return worker.claim_one(imports["engine"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result(timeout=10) for future in [pool.submit(claim), pool.submit(claim)]]
    assert sum(result is not None for result in results) == 1


def expire(imports, identifier):
    with Session(imports["engine"]) as session, session.begin():
        session.execute(
            update(ImportJob)
            .where(ImportJob.id == identifier)
            .values(lease_until=datetime.now(UTC) - timedelta(seconds=1))
        )


def test_expired_worker_cannot_overwrite_reclaimed_task(imports):
    upload(imports)
    old = worker.claim_one(imports["engine"])
    expire(imports, old.job_id)
    new = worker.claim_one(imports["engine"])
    assert new.job_id == old.job_id and new.token != old.token
    result = Extracted([{"locator": "line:1/part:1", "text": "new"}], 3)
    assert worker.complete(imports["engine"], old, result) is False
    assert worker.complete(imports["engine"], new, result) is True
    assert worker.complete(imports["engine"], new, result) is False
    with Session(imports["engine"]) as session:
        assert session.scalar(select(func.count()).select_from(ImportResult)) == 1
        assert session.get(ImportJob, new.job_id).attempts == 2


def test_worker_result_and_success_state_roll_back_if_audit_fails(imports, monkeypatch):
    upload(imports)
    claim = worker.claim_one(imports["engine"])
    result = Extracted([{"locator": "line:1", "text": "synthetic"}], 9)

    def fail(session, *args):
        session.flush()
        raise RuntimeError("injected worker audit failure")

    original = worker.audit
    monkeypatch.setattr(worker, "audit", fail)
    with pytest.raises(RuntimeError, match="injected"):
        worker.complete(imports["engine"], claim, result)
    with Session(imports["engine"]) as session:
        assert session.get(ImportJob, claim.job_id).status == "running"
        assert session.get(ImportResult, claim.job_id) is None
    monkeypatch.setattr(worker, "audit", original)
    assert worker.complete(imports["engine"], claim, result)


def test_expired_attempts_stop_at_three_and_retry_rejected(imports):
    identifier = UUID(upload(imports).json()["id"])
    for _ in range(3):
        claim = worker.claim_one(imports["engine"])
        assert claim.job_id == identifier
        expire(imports, identifier)
    assert worker.claim_one(imports["engine"]) is None
    response = imports["client"].post(
        f"/api/admin/imports/{identifier}/retry", headers=auth(imports)
    )
    assert response.status_code == 409
    with Session(imports["engine"]) as session:
        job = session.get(ImportJob, identifier)
        assert (job.status, job.error_code, job.attempts) == ("failed", "attempt_limit", 3)


def test_parse_failure_can_retry_and_preserves_existing_result(imports):
    good = upload(imports).json()["id"]
    bad = upload(imports, raw=b"broken pdf", kind="pdf").json()["id"]
    assert worker.run_once(imports["engine"], imports["root"])
    assert worker.run_once(imports["engine"], imports["root"])
    client = imports["client"]
    failure = client.get(f"/api/admin/imports/{bad}", headers=auth(imports)).json()
    assert failure["error_code"] == "invalid_file"
    assert "文件损坏" in failure["error_message"]
    assert client.get(f"/api/admin/imports/{bad}/preview", headers=auth(imports)).status_code == 409
    assert client.post(f"/api/admin/imports/{bad}/retry", headers=auth(imports)).status_code == 200
    assert (
        client.get(f"/api/admin/imports/{good}/preview", headers=auth(imports)).status_code == 200
    )
    assert client.post(f"/api/admin/imports/{good}/retry", headers=auth(imports)).status_code == 409


def worker_env(imports):
    return {
        **os.environ,
        "DATABASE_URL": imports["url"],
        "APP_ENV": "test",
        "IMPORT_STORAGE_DIR": str(imports["root"]),
        "PYTHONUTF8": "1",
    }


def test_real_worker_crash_after_claim_is_recovered_by_another_process(imports):
    identifier = UUID(upload(imports).json()["id"])
    code = (
        "import os; from sqlalchemy import create_engine; "
        "from app.config import load_settings; "
        "from app.modules.imports.worker import claim_one; "
        "engine=create_engine(load_settings().database_url.get_secret_value()); "
        "claim_one(engine); os._exit(19)"
    )
    crashed = subprocess.run(
        [sys.executable, "-c", code],
        env=worker_env(imports),
        cwd=PROJECT_ROOT,
        capture_output=True,
        timeout=15,
    )
    assert crashed.returncode == 19
    with Session(imports["engine"]) as session:
        assert session.get(ImportJob, identifier).status == "running"
    expire(imports, identifier)
    recovered = subprocess.run(
        [sys.executable, "-m", "app.modules.imports.worker", "--once"],
        env=worker_env(imports),
        cwd=PROJECT_ROOT,
        capture_output=True,
        timeout=40,
    )
    assert recovered.returncode == 0
    with Session(imports["engine"]) as session:
        job = session.get(ImportJob, identifier)
        assert (job.status, job.attempts) == ("succeeded", 2)
        assert session.get(ImportResult, identifier) is not None


def test_real_http_upload_independent_worker_and_preview(imports, tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    code = (
        "import asyncio,uvicorn; from app.main import create_app; "
        "from app.database import event_loop_factory; "
        f"config=uvicorn.Config(create_app(),host='127.0.0.1',port={port},access_log=False); "
        "runner=asyncio.Runner(loop_factory=event_loop_factory); "
        "runner.run(uvicorn.Server(config).serve())"
    )
    with (tmp_path / "api.log").open("wb") as output:
        process = subprocess.Popen(
            [sys.executable, "-c", code],
            cwd=PROJECT_ROOT,
            env=worker_env(imports),
            stdout=output,
            stderr=output,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=10
            ) as client:
                deadline = time.monotonic() + 15
                while True:
                    try:
                        if client.get("/health/ready").status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    assert time.monotonic() < deadline, "Independent API did not become ready"
                    time.sleep(0.1)
                response = upload(imports, client=client)
                assert response.status_code == 202
                identifier = response.json()["id"]
                completed = subprocess.run(
                    [sys.executable, "-m", "app.modules.imports.worker", "--once"],
                    cwd=PROJECT_ROOT,
                    env=worker_env(imports),
                    capture_output=True,
                    timeout=40,
                )
                assert completed.returncode == 0
                preview = client.get(
                    f"/api/admin/imports/{identifier}/preview",
                    headers=auth(imports),
                    params={"limit": 1, "offset": 1},
                )
                assert preview.status_code == 200
                assert preview.json()["total_units"] == 2
                assert preview.json()["units"][0]["text"] == "课程A，3学分"
                assert (
                    client.get(
                        f"/api/admin/imports/{identifier}", headers=auth(imports, "member")
                    ).status_code
                    == 403
                )
        finally:
            process.terminate()
            process.wait(timeout=10)
    log = (tmp_path / "api.log").read_text(encoding="utf-8", errors="replace")
    assert all(token not in log for token in imports["tokens"].values())
    assert "课程A" not in log
