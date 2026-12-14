"""Read-only review of the 2024 execution-plan template, never a graduation decision."""

import re
from collections import Counter
from decimal import Decimal

from pydantic import BaseModel, Field

from app.modules.imports.plan_pdf import HEADER

AMOUNT = r"(?:[0-9]{1,4}(?:\.[0-9]{1,3})?|\.[0-9]{1,3})"
HEADING = re.compile(rf"([0-9]+\.|\([0-9]+\)|[0-9]+\))\s+(.+?)(?:\s+({AMOUNT})\s*学分)?$")
SECTIONS = {"通识教育", "专业教育", "实践教育"}


class ReviewError(ValueError):
    """Do not produce a partial table for incompatible or ambiguous text."""


class Requirement(BaseModel):
    path: list[str]
    credits: Decimal | None
    locator: str
    text: str
    notes: list[str] = Field(default_factory=list)
    note_locators: list[str] = Field(default_factory=list)


class CourseRow(BaseModel):
    code: str
    name: str
    credits: Decimal
    academic_year: str
    semester: int
    nature: str
    category: str
    path: list[str]
    locator: str


class PlanReview(BaseModel):
    title: str
    minimum_credits: Decimal
    minimum_locator: str
    requirements: list[Requirement]
    courses: list[CourseRow]
    issues: list[str]


def check_totals(
    minimum: Decimal, requirements: list[Requirement], courses: list[CourseRow]
) -> list[str]:
    # Count declared minimums, not every course offered in an elective group.
    issues = []
    children = Counter()
    required = Counter()
    for item in requirements:
        if item.credits is not None:
            children[tuple(item.path[:-1])] += item.credits
    if children[()] != minimum:
        issues.append("三类教育学分合计与最低毕业学分不符")
    for course in courses:
        required[tuple(course.path)] += course.credits
    for item in requirements:
        key = tuple(item.path)
        if item.credits is None:
            continue
        if key in children:
            if children[key] != item.credits:
                issues.append(f"{item.locator} 下级要求合计与上级不符")
        elif len(key) == 3 and key[1] == "专业模块课" and required[key] < item.credits:
            issues.append(f"{item.locator} 组内列出的课程不足要求学分")
        elif len(key) == 2 and key[-1] in {
            "通识必修",
            "专业核心",
            "专业基础",
            "实验教学",
            "实践教学",
        }:
            if required[key] != item.credits:
                issues.append(f"{item.locator} 本节课程学分与标题不符")
    return issues


def review_plan(units: list[dict[str, str]], major: str, year: int) -> PlanReview:
    pages: dict[int, str] = {}
    parts = Counter()
    for unit in units:
        position = re.fullmatch(r"page:([0-9]+)/part:([0-9]+)", unit["locator"])
        if not position or len(unit["locator"]) > 32:
            raise ReviewError
        page, part = map(int, position.groups())
        if page != len(pages) + (page not in pages) or page < 1 or part != parts[page] + 1:
            raise ReviewError
        parts[page] += 1
        pages[page] = pages.get(page, "") + unit["text"]

    title = f"{year}{major}执行计划"
    if not pages or pages[1].split("\n", 1)[0] != title:
        raise ReviewError
    minimum = None
    minimum_locator = ""
    requirements: list[Requirement] = []
    courses: list[CourseRow] = []
    path: list[str] = []
    codes = set()
    issues = []
    has_header = False
    for page, text in pages.items():
        for index, line in enumerate(text.splitlines(), 1):
            if len(line) > 512:
                raise ReviewError
            locator = f"page:{page}/line:{index}"
            if line.startswith("计划学制"):
                match = re.search(rf"最低毕业学分\s+({AMOUNT})\s+授予学位", line)
                if not match or minimum is not None:
                    raise ReviewError
                minimum = Decimal(match[1])
                minimum_locator = locator
            elif match := HEADING.fullmatch(line):
                prefix, name, amount = match.groups()
                level = 1 if prefix.endswith(".") else 2 if prefix.startswith("(") else 3
                if len(path) < level - 1 or (not amount and name != "通识选修"):
                    raise ReviewError
                path = [*path[: level - 1], name]
                requirements.append(
                    Requirement(
                        path=path,
                        credits=Decimal(amount) if amount else None,
                        locator=locator,
                        text=line,
                    )
                )
                has_header = False
            elif line.startswith("课程号"):
                if "".join(line.split()) != HEADER:
                    raise ReviewError
                has_header = True
            elif re.match(r"^[0-9]{6}", line):
                if not has_header or len(path) < 2:
                    raise ReviewError
                cells = line.split("\t")
                if len(cells) != 8:
                    raise ReviewError
                code, name, credit, academic, term, exam, nature, category = cells
                if (
                    not re.fullmatch("[0-9]{6}", code)
                    or not name
                    or not re.fullmatch(AMOUNT, credit)
                    or exam
                    or not re.fullmatch("[0-9]{4}-[0-9]{4}", academic)
                    or int(academic[:4]) + 1 != int(academic[5:])
                    or term not in {"1", "2"}
                    or not nature
                    or not category
                    or (path[1] == "专业模块课" and len(path) != 3)
                ):
                    raise ReviewError
                if code in codes:
                    issues.append(f"{locator} 课程号 {code} 重复出现，保留记录待核对")
                codes.add(code)
                if path[1] != "专业模块课" and category != path[1]:
                    issues.append(f"{locator} 行类别与所在章节不一致")
                courses.append(
                    CourseRow(
                        code=code,
                        name=name,
                        credits=Decimal(credit),
                        academic_year=academic,
                        semester=int(term),
                        nature=nature,
                        category=category,
                        path=path,
                        locator=locator,
                    )
                )
            elif "\t" in line or re.search(r"[0-9]{4}-[0-9]{4}", line):
                raise ReviewError
            elif requirements and (
                re.search("[\u4e00-\u9fff]", line) or re.fullmatch(r"[0-9]{1,5}", line)
            ):
                requirements[-1].notes.append(line)
                requirements[-1].note_locators.append(locator)
    sections = [r.path[0] for r in requirements if len(r.path) == 1]
    if minimum is None or not courses or len(sections) != 3 or set(sections) != SECTIONS:
        raise ReviewError
    return PlanReview(
        title=title,
        minimum_credits=minimum,
        minimum_locator=minimum_locator,
        requirements=requirements,
        courses=courses,
        issues=issues + check_totals(minimum, requirements, courses),
    )
