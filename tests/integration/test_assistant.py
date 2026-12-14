from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.assistant.models import ChatRun
from app.modules.identity.models import AuditEvent
from tests.integration.test_business_tools import live_plan
from tests.integration.test_publications import auth

pytestmark = pytest.mark.integration


def test_chat_pair_history_replay_and_foreign_owner_isolation(publications):
    p = publications
    row = live_plan(p)
    data = {"question": "最低毕业学分是多少", "rule_version_ids": [row["id"]]}
    key = uuid4().hex
    headers = {**auth(p, "member"), "Idempotency-Key": key}
    response = p["client"].post("/api/chat", headers=headers, json=data)
    assert response.status_code == 200, response.text
    output = response.json()
    assert output["status"] == "completed"
    assert output["response"]["mode"] == "evidence_only"
    assert output["response"]["pinned_versions"][0]["rule_version_id"] == row["id"]
    assert p["client"].post("/api/chat", headers=headers, json=data).json() == output
    assert (
        p["client"]
        .post("/api/chat", headers=headers, json={**data, "question": "不同问题"})
        .status_code
        == 409
    )
    run_id = output["run_id"]
    assert p["client"].get("/api/chat/runs/" + run_id, headers=auth(p)).status_code == 404
    conversation = output["response"]["conversation_id"]
    history = p["client"].get("/api/chat/conversations/" + conversation, headers=auth(p, "member"))
    assert history.status_code == 200 and len(history.json()) == 1
    assert (
        p["client"].get("/api/chat/conversations/" + conversation, headers=auth(p)).status_code
        == 404
    )
    with Session(p["engine"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.resource_id == UUID(run_id), AuditEvent.action == "chat.complete")
            )
            == 1
        )


def test_running_chat_expiration_is_explicit_not_replayed_automatically(publications):
    p = publications
    row = live_plan(p)
    data = {"question": "查询学分", "rule_version_ids": [row["id"]]}
    headers = {**auth(p, "member"), "Idempotency-Key": uuid4().hex}
    completed = p["client"].post("/api/chat", headers=headers, json=data).json()
    with Session(p["engine"]) as session, session.begin():
        run = session.get(ChatRun, UUID(completed["run_id"]))
        run.status = "running"
        run.response = None
        run.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    result = p["client"].get("/api/chat/runs/" + completed["run_id"], headers=auth(p, "member"))
    assert result.status_code == 200
    assert result.json()["status"] == "failed"
    assert result.json()["response"]["error"] == "execution_interrupted"
    assert p["client"].post("/api/chat", headers=headers, json=data).json()["status"] == "failed"


def test_chat_capacity_rejects_then_recovers_and_metrics_are_admin_only(publications):
    p = publications
    row = live_plan(p)
    client = p["client"]
    limiter = client.app.state.agent_limiter
    borrowers = [object(), object()]
    for borrower in borrowers:
        client.portal.call(limiter.acquire_on_behalf_of_nowait, borrower)
    try:
        response = client.post(
            "/api/chat", json={"question": "学分", "rule_version_ids": [row["id"]]}
        )
        assert response.status_code == 429 and response.headers["Retry-After"] == "1"
    finally:
        for borrower in borrowers:
            client.portal.call(limiter.release_on_behalf_of, borrower)
    assert (
        client.post(
            "/api/chat", json={"question": "学分", "rule_version_ids": [row["id"]]}
        ).status_code
        == 200
    )
    assert client.get("/api/metrics", headers=auth(p, "member")).status_code == 403
    metrics = client.get("/api/metrics", headers=auth(p)).json()
    assert any(r["route"] == "/api/chat" and r["status"] == 429 for r in metrics["requests"])
    assert not any(row["id"] in r["route"] for r in metrics["requests"])


def test_failed_completion_never_persists_half_a_turn(publications, monkeypatch):
    from app.modules.assistant import service

    p = publications
    row = live_plan(p)
    headers = {**auth(p, "member"), "Idempotency-Key": uuid4().hex}

    async def fail(*args, **kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(service, "run_agent", fail)
    # Application middleware deliberately returns a safe 500, preserving the reservation as failed.
    response = p["client"].post(
        "/api/chat", headers=headers, json={"question": "学分", "rule_version_ids": [row["id"]]}
    )
    assert response.status_code == 500
    with Session(p["engine"]) as session:
        run = session.scalar(
            select(ChatRun).where(ChatRun.idempotency_key == headers["Idempotency-Key"])
        )
        assert run.status == "failed" and run.conversation_id is None
        assert run.response["error"] == "execution_failed"
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.resource_id == run.id, AuditEvent.action == "chat.failed")
            )
            == 1
        )


def test_simultaneous_same_key_starts_only_one_execution(publications, monkeypatch):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    from app.modules.assistant import service

    p = publications
    row = live_plan(p)
    original = service.run_agent
    calls = []

    async def slow(*args, **kwargs):
        calls.append(1)
        await asyncio.sleep(0.2)
        return await original(*args, **kwargs)

    monkeypatch.setattr(service, "run_agent", slow)
    key = uuid4().hex
    headers = {**auth(p, "member"), "Idempotency-Key": key}
    data = {"question": "学分", "rule_version_ids": [row["id"]]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(p["client"].post, "/api/chat", headers=headers, json=data) for _ in range(2)
        ]
        replies = [f.result() for f in futures]
    assert all(r.status_code == 200 for r in replies)
    assert len(calls) == 1
    assert len({r.json()["run_id"] for r in replies}) == 1
    replay = p["client"].post("/api/chat", headers=headers, json=data).json()
    assert replay["status"] == "completed"
