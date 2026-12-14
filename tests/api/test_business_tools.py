from uuid import uuid4

from app.modules.catalog.search import search
from app.modules.publications.models import SourceRelease
from app.modules.publications.rules import build_rules
from app.modules.studies.calculator import calculate
from app.modules.studies.schemas import StudyInput, StudyRecord
from tests.api.test_plan_rules import SCOPE, draft


def plan():
    return build_rules(uuid4(), "a" * 64, SCOPE, draft())


def test_duplicate_transcript_rows_count_once_and_conflicts_stay_unknown():
    p = plan()
    records = [StudyRecord(course_code="000000", status="passed")] * 3
    data = StudyInput(rule_version_id=uuid4(), records=records)
    result = calculate(p, data)
    assert result["credited_unique_total"] == "3"
    assert result["unique_input_codes"] == 1
    assert result["rules"][-1]["state"] == "covered"
    conflict = data.model_copy(
        update={"records": records + [StudyRecord(course_code="000000", status="failed")]}
    )
    assert calculate(p, conflict)["credited_unique_total"] == "0"
    assert calculate(p, conflict)["overall"] == "unknown"


def test_credit_mismatch_and_unknown_code_are_not_silently_recognized():
    p = plan()
    data = StudyInput(
        rule_version_id=uuid4(),
        records=[
            StudyRecord(course_code="000000", status="passed", claimed_credits="5"),
            StudyRecord(course_code="999999", status="passed"),
        ],
    )
    result = calculate(p, data)
    assert result["credited_unique_total"] == "0"
    assert len(result["diagnostics"]) == 2
    assert result["rules"][-1]["state"] == "unknown"


def test_incomplete_transcript_cannot_turn_missing_records_into_failed():
    p = plan()
    data = StudyInput(rule_version_id=uuid4(), records=[])
    assert calculate(p, data)["rules"][-1]["state"] == "unknown"
    data.transcript_complete = True
    assert calculate(p, data)["rules"][-1]["state"] == "not_covered"
    assert calculate(p, data)["overall"] == "unknown"


def test_pairing_pending_prevents_numeric_credits_being_full_rule_approval():
    p = build_rules(uuid4(), "a" * 64, SCOPE, draft(name="对应理论课"))
    data = StudyInput(
        rule_version_id=uuid4(), records=[StudyRecord(course_code="000000", status="passed")]
    )
    result = calculate(p, data)
    assert result["rules"][-1]["credited_credits"] == "3"
    assert result["rules"][-1]["state"] == "unknown"


def test_keyword_search_keeps_source_location_and_bound_top_k():
    source = SourceRelease(
        id=uuid4(),
        manifest_sha256="b" * 64,
        units=[
            {"locator": "page:1/part:1", "text": "数据库系统为专业核心课程，3学分。"},
            {"locator": "page:2/part:1", "text": "大学英语为通识必修，2学分。"},
        ],
    )
    result = search(source, "数据库系统", 1)
    assert len(result) == 1 and result[0]["locator"].startswith("page:1/")
    assert result[0]["source_release_id"] == str(source.id)
    assert search(source, "教材价格", 5) == []
