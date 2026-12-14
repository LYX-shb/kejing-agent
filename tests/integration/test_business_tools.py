from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.identity.models import AuditEvent
from tests.integration.test_publications import (
    approve_rule,
    auth,
    build_rule_version,
    make_rule_source,
    rule_switch,
)

pytestmark = pytest.mark.integration


def live_plan(p, **kwargs):
    row = build_rule_version(p, make_rule_source(p, **kwargs))
    approve_rule(p, row)
    assert rule_switch(p, row, 0).status_code == 200
    return row


def test_public_catalog_excludes_drafts_and_admin_preview_is_explicit(publications):
    p = publications
    row = build_rule_version(p, make_rule_source(p, approved=False))
    assert p["client"].get("/api/plans").json() == []
    assert p["client"].get("/api/plans?preview=true").status_code == 403
    assert p["client"].get("/api/plans?preview=true", headers=auth(p, "member")).status_code == 403
    preview = p["client"].get("/api/plans?preview=true", headers=auth(p))
    assert preview.status_code == 200 and preview.json()[0]["rule_version_id"] == row["id"]
    assert p["client"].get("/api/plans/" + row["id"]).status_code == 404


def test_live_plan_compare_uses_all_courses_and_scopes_search(publications):
    p = publications
    a = live_plan(p)
    b = live_plan(p, major="合成专业B")
    catalog = p["client"].get("/api/plans")
    assert catalog.status_code == 200 and len(catalog.json()) == 2
    result = p["client"].post("/api/plans/compare", json={"rule_version_ids": [a["id"], b["id"]]})
    assert result.status_code == 200
    assert result.json()["common_codes"] == ["000001", "000002", "000003"]
    assert len(result.json()["all_courses"]) == 3
    assert result.json()["shared_code_is_equivalence"] is False
    evidence = p["client"].get(
        "/api/plans/" + a["id"] + "/search", params={"q": "学分", "top_k": 1}
    )
    assert evidence.status_code == 200
    assert all(
        r["source_release_id"] == a["source_release_id"] for r in evidence.json()["evidence"]
    )
    assert (
        p["client"]
        .post("/api/plans/compare", json={"rule_version_ids": [a["id"], a["id"]]})
        .status_code
        == 422
    )
    assert (
        p["client"]
        .get("/api/plans/" + a["id"] + "/search", params={"q": "课程", "top_k": 11})
        .status_code
        == 422
    )


def test_study_snapshot_owner_replay_conflict_and_audit_atomicity(publications, monkeypatch):
    from app.modules.studies import service

    p = publications
    row = live_plan(p)
    payload = {
        "rule_version_id": row["id"],
        "records": [{"course_code": "000001", "status": "passed"}],
    }
    key = uuid4().hex
    headers = {**auth(p, "member"), "Idempotency-Key": key}
    response = p["client"].post("/api/studies", headers=headers, json=payload)
    assert response.status_code == 201
    first = response.json()
    assert first["result"]["credited_unique_total"] == "1"
    assert p["client"].post("/api/studies", headers=headers, json=payload).json() == first
    assert (
        p["client"]
        .post("/api/studies", headers=headers, json={**payload, "transcript_complete": True})
        .status_code
        == 409
    )
    assert p["client"].get("/api/studies/" + first["id"], headers=auth(p)).status_code == 404
    assert len(p["client"].get("/api/studies", headers=auth(p, "member")).json()) == 1
    with Session(p["engine"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.resource_id == UUID(first["id"]),
                    AuditEvent.action == "study.snapshot",
                )
            )
            == 1
        )

    def fail(*args, **kwargs):
        raise RuntimeError("injected study audit failure")

    monkeypatch.setattr(service, "record_audit", fail)
    bad_headers = {**auth(p, "member"), "Idempotency-Key": uuid4().hex}
    assert p["client"].post("/api/studies", headers=bad_headers, json=payload).status_code == 500
    assert len(p["client"].get("/api/studies", headers=auth(p, "member")).json()) == 1
    # The fixture deletes this owner's records before its rule versions.
