from decimal import Decimal

import pytest

from app.modules.imports.plan_pdf import Cell, LayoutError, ordered_text
from app.modules.publications.plan_review import ReviewError, review_plan

HEADER = "课程号\t课程名称\t学分\t建议修读学年\t学期\t考试方式\t课程性质\t课程类别"
FIRST = f"""2024合成专业执行计划
计划学制\t4 年\t最低毕业学分\t4.5\t授予学位
1.\t通识教育 1 学分
(1)\t通识必修 1 学分
{HEADER}
000001\t同名课\t1\t2024-2025\t1\t\t必修\t通识必修
2.\t专业教育 3 学分
(1)\t专业模块课 3 学分
1)\t任选一门 3 学分
{HEADER}
000002\t同名课\t3\t2025-2026\t2\t\t选修\t专业选修"""
SECOND = f"""000003\t候选课\t3\t2025-2026\t2\t\t选修\t专业选修
3.\t实践教育 .5 学分
(1)\t实验教学 .5 学分
{HEADER}
000004\t实验课\t0.5\t2025-2026\t2\t\t实践\t实验教学"""


def inspect(first=FIRST, second=SECOND, major="合成专业"):
    return review_plan(
        [
            {"locator": "page:1/part:1", "text": first},
            {"locator": "page:2/part:1", "text": second[:4]},
            {"locator": "page:2/part:2", "text": second[4:]},
        ],
        major,
        2024,
    )


def test_plan_layout_orders_headings_after_previous_rows_and_keeps_exam_blank():
    data = [
        Cell(70, 200, "专业核心"),
        Cell(72, 500, "000001"),
        Cell(121, 505, "长课程名"),
        Cell(260, 500, "0.5"),
        Cell(295, 500, "2024-2025"),
        Cell(362, 500, "2"),
        Cell(441, 500, "必修"),
        Cell(480, 500, "通识必修"),
        Cell(121, 485, "English"),
    ]
    assert ordered_text(data) == (
        "000001\t长课程名\t0.5\t2024-2025\t2\t\t必修\t通识必修\nEnglish\n专业核心"
    )
    with pytest.raises(LayoutError):
        ordered_text(data[:2] + data[3:])


def test_review_keeps_electives_on_next_page_and_checks_minimum_not_catalog_sum():
    report = inspect()
    assert report.minimum_credits == Decimal("4.5") and report.issues == []
    assert sum(c.credits for c in report.courses) == Decimal("7.5")
    assert report.courses[2].path == ["专业教育", "专业模块课", "任选一门"]
    assert report.courses[2].locator == "page:2/line:1"
    assert report.courses[0].code != report.courses[1].code
    assert report.courses[0].name == report.courses[1].name


def test_review_retains_eligibility_notes_and_code_with_location():
    report = inspect(
        FIRST.replace(
            "1)\t任选一门 3 学分", "1)\t任选一门 3 学分\n见课程归属，在A系列,公选课中选择\n203"
        )
    )
    requirement = report.requirements[-3]
    assert requirement.notes == ["见课程归属，在A系列,公选课中选择", "203"]
    assert len(requirement.note_locators) == 2


def test_review_retains_conflicting_evidence_and_flags_discrepancies():
    report = inspect(FIRST.replace("4.5", "5"), SECOND.replace("000003", "000002"))
    assert len(report.courses) == 4
    assert any("重复" in issue for issue in report.issues)
    assert any("最低毕业" in issue for issue in report.issues)
    assert inspect(second=SECOND.replace("0.5", "1")).issues
    assert inspect(first=FIRST.replace("任选一门 3", "任选一门 7")).issues


def test_review_rejects_wrong_scope_incomplete_or_ambiguous_table():
    with pytest.raises(ReviewError):
        inspect(major="另一专业")
    for broken in [
        SECOND.replace("2025-2026", "2025-2028"),
        SECOND.replace("\t\t", "\t"),
        SECOND.replace("3.\t实践教育 .5 学分", ""),
        SECOND.replace("000003", "课程不明"),
    ]:
        with pytest.raises(ReviewError):
            inspect(second=broken)
