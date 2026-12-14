"""Reading order for the text-based execution-plan export. Other PDFs use plain text."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from pypdf import PageObject

TITLE = re.compile(r"20[0-9]{2}.+执行计划")
HEADER = "课程号课程名称学分建议修读学年学期考试方式课程性质课程类别"


class LayoutError(ValueError):
    """The document matches the plan template but has an ambiguous table."""


@dataclass(frozen=True)
class Cell:
    x: float
    y: float
    text: str


def ordered_text(cells: Iterable[Cell]) -> str:
    # In this export long Chinese names sit up to 5pt above the row baseline.
    # Adjacent lines are at least 15pt apart. Never join across pages.
    lines: list[list[Cell]] = []
    for cell in sorted(cells, key=lambda c: -c.y):
        if not lines or lines[-1][0].y - cell.y > 5.1:
            lines.append([])
        lines[-1].append(cell)

    output = []
    for line in lines:
        # Equal x positions in the summary retain PDF stream order.
        values = [c.text for c in sorted(line, key=lambda c: c.x)]
        if values[0] == "课程号":
            if "".join("".join(values).split()) != HEADER or len(values) != 8:
                raise LayoutError
        elif re.fullmatch(r"[0-9]{6}", values[0]):
            if len(values) != 7 or not re.fullmatch(r"\d{4}-\d{4}", values[3]):
                raise LayoutError
            # The exam column is empty in these files. Keep its position explicit.
            values.insert(5, "")
        elif any(re.fullmatch(r"\d{4}-\d{4}", v) for v in values):
            raise LayoutError
        output.append("\t".join(values))
    return "\n".join(output)


def read_page(page: PageObject, plan: bool | None) -> tuple[str, bool]:
    if plan is False:
        return page.extract_text() or "", False
    cells = []
    unsupported = bool(page.rotation)

    def collect(text: str, cm: list, tm: list, font: dict | None, size: float) -> None:
        nonlocal unsupported
        if not text.strip():
            return
        if cm != [1, 0, 0, 1, 0, 0] or tm[1] or tm[2]:
            unsupported = True
        cells.append(Cell(tm[4], tm[5], text.strip()))

    plain = page.extract_text(visitor_text=collect) or ""
    if plan is None:
        plan = bool(
            cells
            and TITLE.fullmatch(cells[0].text)
            and "最低毕业学分" in plain
            and HEADER in "".join(plain.split())
        )
    if not plan:
        return plain, False
    if unsupported or "".join(plain.split()) != "".join("".join(c.text.split()) for c in cells):
        raise LayoutError
    return ordered_text(cells), True
