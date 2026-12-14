"""Real PostgreSQL publication tests; all curriculum text is explicitly synthetic."""

import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import event_loop_factory
from app.main import create_app
from app.modules.identity.models import AuditEvent, AuthSession, User
from app.modules.identity.security import hash_password, token_digest
from app.modules.imports.models import ImportJob, ImportResult
from app.modules.publications import service
from app.modules.publications.models import PublicationEvent, PublicationPointer, SourceRelease

pytestmark = pytest.mark.integration
BASE = "/api/admin/source-releases"
APPROVAL = {
    "decision": "approved",
    "scope_confirmed": True,
    "text_confirmed": True,
    "conflicts_resolved": True,
    "note": "合成资料核对声明，仅供测试",
}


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
            session.execute(
                delete(PublicationPointer).where(PublicationPointer.scope_key.in_(scope_keys))
            )
            session.execute(delete(AuditEvent).where(AuditEvent.resource_id.in_(release_ids)))
            session.execute(delete(SourceRelease).where(SourceRelease.import_job_id.in_(job_ids)))
            session.execute(delete(ImportResult).where(ImportResult.job_id.in_(job_ids)))
            session.execute(delete(ImportJob).where(ImportJob.id.in_(job_ids)))
        engine.dispose()


def auth(p, role="admin"):
    return {"Authorization": "Bearer " + p["tokens"][role]}


def candidate(p, **kwargs):
    response = p["client"].post(BASE, headers=auth(p), json={"import_job_id": p["seed"](**kwargs)})
    assert response.status_code == 201, response.text
    data = response.json()
    p["keys"].append(data["scope_key"])
    return data


def approve(p, release):
    response = p["client"].post(
        BASE + "/" + release["id"] + "/review", headers=auth(p), json=APPROVAL
    )
    assert response.status_code == 200, response.text


def switch(p, release, generation, *, action="publish", key=None):
    return p["client"].post(
        f"{BASE}/scopes/{key or release['scope_key']}/{action}",
        headers=auth(p),
        json={
            "release_id": release["id"],
            "expected_generation": generation,
            "reason": "合成测试切换资料版本",
        },
    )


def current(p, release):
    return p["client"].get(f"{BASE}/scopes/{release['scope_key']}", headers=auth(p)).json()


def events(p):
    with Session(p["engine"]) as session:
        return list(
            session.scalars(
                select(PublicationEvent)
                .where(PublicationEvent.scope_key.in_(p["keys"]))
                .order_by(PublicationEvent.generation)
            )
        )


def test_all_publication_routes_require_admin(publications):
    p = publications
    routes = [
        ("post", ""),
        ("get", "/" + str(uuid4())),
        ("get", "/" + str(uuid4()) + "/preview"),
        ("get", "/" + str(uuid4()) + "/plan-review"),
        ("get", "/" + str(uuid4()) + "/plan-rules"),
        ("post", "/" + str(uuid4()) + "/review"),
        ("get", "/scopes/" + "a" * 64),
        ("get", "/scopes/" + "a" * 64 + "/versions"),
        ("post", "/scopes/" + "a" * 64 + "/publish"),
        ("post", "/scopes/" + "a" * 64 + "/rollback"),
    ]
    for method, path in routes:
        call = getattr(p["client"], method)
        assert call(BASE + path).status_code == 401
        assert call(BASE + path, headers=auth(p, "member")).status_code == 403


def test_candidate_requires_successful_complete_import(publications):
    p = publications
    assert (
        p["client"].post(BASE, headers=auth(p), json={"import_job_id": str(uuid4())}).status_code
        == 404
    )
    for kwargs in ({"status": "queued"}, {"status": "failed"}, {"malformed": True}):
        response = p["client"].post(
            BASE, headers=auth(p), json={"import_job_id": p["seed"](**kwargs)}
        )
        assert response.status_code == 409


def test_concurrent_candidate_replay_creates_one_snapshot_and_audit(publications):
    p = publications
    job_id = p["seed"]()
    barrier = Barrier(3)

    def send():
        barrier.wait(timeout=5)
        return p["client"].post(BASE, headers=auth(p), json={"import_job_id": job_id})

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = [future.result(timeout=15) for future in [pool.submit(send) for _ in range(3)]]
    assert [r.status_code for r in results] == [201] * 3
    assert len({r.json()["id"] for r in results}) == 1
    release = results[0].json()
    p["keys"].append(release["scope_key"])
    assert release["artifact_kind"] == "source_text" and release["course_rules_verified"] is False
    assert current(p, release)["generation"] == 0
    assert current(p, release)["release_id"] is None
    with Session(p["engine"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.resource_id == UUID(release["id"]),
                    AuditEvent.action == "release.candidate",
                )
            )
            == 1
        )


def test_same_version_label_conflict_does_not_overwrite_and_scopes_stay_separate(publications):
    p = publications
    first = candidate(p)
    response = p["client"].post(
        BASE, headers=auth(p), json={"import_job_id": p["seed"](text="同标签的不同内容")}
    )
    assert response.status_code == 409
    later = candidate(p, version="synthetic-v2")
    other = candidate(p, major="另一个合成专业")
    assert first["scope_key"] == later["scope_key"] != other["scope_key"]
    assert current(p, first)["release_id"] is None


def test_review_gate_rejection_and_final_decision_are_enforced(publications):
    p = publications
    release = candidate(p)
    url = BASE + "/" + release["id"] + "/review"
    for data in (
        {**APPROVAL, "text_confirmed": False},
        {**APPROVAL, "text_confirmed": "true"},
        {**APPROVAL, "note": "  "},
    ):
        assert p["client"].post(url, headers=auth(p), json=data).status_code == 422
    assert switch(p, release, 0).status_code == 409
    result = p["client"].post(
        url, headers=auth(p), json={"decision": "rejected", "note": "合成数据存在缺漏，拒绝"}
    )
    assert result.status_code == 200, result.text
    assert result.json()["review_status"] == "rejected"
    assert p["client"].post(url, headers=auth(p), json=APPROVAL).status_code == 409
    assert switch(p, release, 0).status_code == 409
    assert events(p) == []


def test_publish_new_version_and_rollback_preserve_pinned_old_snapshot(publications):
    p = publications
    first = candidate(p)
    approve(p, first)
    assert switch(p, first, 0).status_code == 200
    pinned_id = current(p, first)["release_id"]
    later = candidate(p, version="synthetic-v2", text="合成课程B，4学分")
    approve(p, later)
    assert switch(p, later, 0).status_code == 409
    assert switch(p, later, 1).status_code == 200
    preview = p["client"].get(BASE + "/" + pinned_id + "/preview", headers=auth(p)).json()
    assert preview["release_id"] == first["id"]
    assert preview["manifest_sha256"] == first["manifest_sha256"]
    assert preview["units"] == [{"locator": "line:1", "text": "合成课程A，3学分"}]
    assert preview["course_rules_verified"] is False
    assert switch(p, first, 2, action="rollback").status_code == 200
    assert current(p, first)["release_id"] == first["id"]
    history = events(p)
    assert [e.generation for e in history] == [1, 2, 3]
    assert [e.action for e in history] == ["publish", "publish", "rollback"]
    assert [e.previous_release_id for e in history] == [None, UUID(first["id"]), UUID(later["id"])]


def test_concurrent_publication_expected_generation_has_one_winner(publications):
    p = publications
    releases = [candidate(p), candidate(p, version="synthetic-v2")]
    for release in releases:
        approve(p, release)
    barrier = Barrier(2)

    def send(release):
        barrier.wait(timeout=5)
        return switch(p, release, 0)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, releases))
    assert sorted(r.status_code for r in responses) == [200, 409]
    winning = next(r.json() for r in responses if r.status_code == 200)
    assert current(p, releases[0]) == winning
    assert len(events(p)) == 1


def test_rollback_requires_previously_effective_same_scope_release(publications):
    p = publications
    first = candidate(p)
    never_used = candidate(p, version="synthetic-v2")
    other = candidate(p, major="别的合成专业")
    for release in (first, never_used, other):
        approve(p, release)
    assert switch(p, first, 0).status_code == 200
    assert switch(p, never_used, 1, action="rollback").status_code == 409
    assert switch(p, other, 1, key=first["scope_key"]).status_code == 409
    assert switch(p, other, 1, action="rollback", key=first["scope_key"]).status_code == 409
    assert switch(p, first, 1, action="rollback").status_code == 409
    assert current(p, first)["generation"] == 1


def test_audit_constraint_failure_rolls_back_pointer_event_and_review(publications, monkeypatch):
    p = publications
    first, later = candidate(p), candidate(p, version="synthetic-v2")
    approve(p, first)
    assert switch(p, first, 0).status_code == 200

    def invalid_audit(session, **kwargs):
        # A real DB constraint fails on commit, after pending pointer/event/review mutations.
        session.add(AuditEvent(action=None, outcome="success", request_id="injected-test"))

    with monkeypatch.context() as patch:
        patch.setattr(service, "record_audit", invalid_audit)
        result = p["client"].post(
            BASE + "/" + later["id"] + "/review", headers=auth(p), json=APPROVAL
        )
        assert result.status_code == 500 and "injected" not in result.text
    state = p["client"].get(BASE + "/" + later["id"], headers=auth(p)).json()
    assert state["review_status"] == "pending"
    approve(p, later)
    with monkeypatch.context() as patch:
        patch.setattr(service, "record_audit", invalid_audit)
        assert switch(p, later, 1).status_code == 500
    assert current(p, first)["release_id"] == first["id"]
    assert current(p, first)["generation"] == 1
    assert len(events(p)) == 1
    assert switch(p, later, 1).status_code == 200


def test_candidate_snapshot_survives_import_result_changes(publications):
    p = publications
    release = candidate(p)
    with Session(p["engine"]) as session, session.begin():
        result = session.get(ImportResult, UUID(release["import_job_id"]))
        result.units = [{"locator": "line:1", "text": "被修改的导入结果"}]
        result.character_count = len("被修改的导入结果")
    response = p["client"].get(BASE + "/" + release["id"] + "/preview", headers=auth(p))
    assert response.status_code == 200
    assert response.json()["units"][0]["text"] == "合成课程A，3学分"
    approve(p, release)
    assert switch(p, release, 0).status_code == 200


def test_manifest_corruption_blocks_approval_and_publish(publications):
    p = publications
    release = candidate(p)
    with Session(p["engine"]) as session, session.begin():
        row = session.get(SourceRelease, UUID(release["id"]))
        original = row.units
        row.units = [{"locator": "line:1", "text": "快照被直接篡改"}]
    url = BASE + "/" + release["id"] + "/review"
    assert p["client"].post(url, headers=auth(p), json=APPROVAL).status_code == 409
    with Session(p["engine"]) as session, session.begin():
        session.get(SourceRelease, UUID(release["id"])).units = original
    approve(p, release)
    with Session(p["engine"]) as session, session.begin():
        session.get(SourceRelease, UUID(release["id"])).manifest_sha256 = "0" * 64
    assert switch(p, release, 0).status_code == 409
    assert current(p, release)["release_id"] is None


def test_publication_input_and_preview_bounds(publications):
    p = publications
    release = candidate(p)
    review = p["client"].get(BASE + "/" + release["id"] + "/plan-review", headers=auth(p))
    assert review.status_code == 409
    url = BASE + "/" + release["id"] + "/preview"
    for params in ({"limit": 21}, {"limit": 0}, {"offset": -1}):
        assert p["client"].get(url, headers=auth(p), params=params).status_code == 422
    assert p["client"].get(url, headers=auth(p), params={"offset": 1}).json()["units"] == []
    assert switch(p, release, "0").status_code == 422
    assert p["client"].get(BASE + "/scopes/invalid", headers=auth(p)).status_code == 422
    assert p["client"].get(BASE + "/scopes/" + "f" * 64, headers=auth(p)).status_code == 404


def test_version_history_is_scoped_and_bounded(publications):
    p = publications
    first = candidate(p)
    later = candidate(p, version="synthetic-v2")
    candidate(p, major="别的专业")
    approve(p, first)
    url = f"{BASE}/scopes/{first['scope_key']}/versions"
    response = p["client"].get(url, headers=auth(p))
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [later["id"], first["id"]]
    assert response.json()[1]["reviewed_by"] is not None
    assert response.json()[1]["reviewed_at"] is not None
    assert len(p["client"].get(url, headers=auth(p), params={"limit": 1}).json()) == 1
    assert p["client"].get(url, headers=auth(p), params={"offset": 2}).json() == []
    assert p["client"].get(url, headers=auth(p), params={"limit": 51}).status_code == 422


def test_candidate_audit_failure_leaves_no_snapshot_or_pointer(publications, monkeypatch):
    p = publications
    job_id = p["seed"]()

    def fail(session, **kwargs):
        session.add(AuditEvent(action=None, outcome="success", request_id="injected-test"))

    with monkeypatch.context() as patch:
        patch.setattr(service, "record_audit", fail)
        result = p["client"].post(BASE, headers=auth(p), json={"import_job_id": job_id})
        assert result.status_code == 500
    with Session(p["engine"]) as session:
        assert (
            session.scalar(select(SourceRelease).where(SourceRelease.import_job_id == UUID(job_id)))
            is None
        )
        scope = session.get(ImportJob, UUID(job_id)).scope
        key = service.digest_json(
            {name: scope[name] for name in ("school", "college", "major", "admission_year")}
        )
        assert session.get(PublicationPointer, key) is None
    result = p["client"].post(BASE, headers=auth(p), json={"import_job_id": job_id})
    assert result.status_code == 201
    p["keys"].append(result.json()["scope_key"])


def test_plan_rules_endpoint_pins_scope_manifest_and_rejects_tampering(publications):
    from app.modules.imports.parser import PDF_REVISION

    p = publications
    job_id = p["seed"]()
    header = "课程号\t课程名称\t学分\t建议修读学年\t学期\t考试方式\t课程性质\t课程类别"
    lines = ["2024合成专业执行计划", "计划学制\t4 年\t最低毕业学分\t3\t授予学位"]
    for i, (group, category, nature) in enumerate(
        [
            ("通识教育", "通识必修", "必修"),
            ("专业教育", "专业核心", "必修"),
            ("实践教育", "实验教学", "实践"),
        ],
        1,
    ):
        lines.extend(
            [
                f"{i}.\t{group} 1 学分",
                f"(1)\t{category} 1 学分",
                header,
                f"{i:06}\t同名课程\t1\t2024-2025\t1\t\t{nature}\t{category}",
            ]
        )
    source = "\n".join(lines)
    with Session(p["engine"]) as session, session.begin():
        result = session.get(ImportResult, UUID(job_id))
        result.parser_revision = PDF_REVISION
        result.units = [{"locator": "page:1/part:1", "text": source}]
        result.character_count = len(source)
    response = p["client"].post(BASE, headers=auth(p), json={"import_job_id": job_id})
    assert response.status_code == 201
    release = response.json()
    p["keys"].append(release["scope_key"])
    url = BASE + "/" + release["id"] + "/plan-rules"
    first = p["client"].get(url, headers=auth(p))
    assert first.status_code == 200
    result = first.json()
    assert result["release_id"] == release["id"]
    assert result["manifest_sha256"] == release["manifest_sha256"]
    assert result["scope"] == release["scope"]
    assert result["course_rules_verified"] is result["ready_for_student_progress"] is False
    assert result["blocking_issues"] == []
    assert len({c["id"] for c in result["courses"]}) == 3
    assert [r["kind"] for r in result["rules"]].count("all_courses") == 3
    assert current(p, release)["release_id"] is None
    assert p["client"].get(url, headers=auth(p)).json() == result
    with Session(p["engine"]) as session, session.begin():
        session.get(SourceRelease, UUID(release["id"])).manifest_sha256 = "0" * 64
    assert p["client"].get(url, headers=auth(p)).status_code == 409
