"""Explain fixed-plan facts using the exact extracted rows behind them."""

import hashlib
import json
import re
import time

from app.modules.assistant.tools import ToolContext

UNKNOWN = re.compile(
    "教材|书目|同卷|同场|试卷|一起考|考试安排|互认|抵扣|替代|就业率|薪资|录取|排名|保研"
)
PERSONAL = re.compile(
    "我还差|我.*(?:修了|通过|修完|能毕业|可以毕业|学分够|修够)|修读进度|个人进度|我的成绩|我的学分|还要修|修读记录"
)
COMPARE = re.compile("对比|比较|区别|差异|侧重|不同|共同|有什么不一样|怎么选|哪个好|各自|相同")
MINIMUM = re.compile(
    "最低.*学分|毕业(?!论文|设计|实习).*学分|学分.*毕业|总学分|一共.*学分|要修满|修满多少"
)
CORE = re.compile("核心课|专业核心|主要学什么|主修什么|重点学什么")


def _pages(units: list[dict]) -> dict[str, list[str]]:
    pages: dict[str, str] = {}
    for unit in units:
        page = unit["locator"].split("/")[0]
        pages[page] = pages.get(page, "") + unit["text"]
    return {k: v.splitlines() for k, v in pages.items()}


def _line(pages: dict[str, list[str]], locator: str) -> str:
    page, _, position = locator.partition("/line:")
    lines = pages.get(page, [])
    index = int(position) if position.isdigit() else 0
    return lines[index - 1] if 0 < index <= len(lines) else ""


def _cite(ctx: ToolContext, key: str, rows: list[tuple[str, str]]) -> None:
    source = ctx.sources[key]
    for locator, text in rows:
        identifier = hashlib.sha256(f"{key}/{source.id}/{locator}/{text}".encode()).hexdigest()[:24]
        ctx.evidence[identifier] = dict(
            id=identifier,
            rule_version_id=key,
            source_release_id=str(source.id),
            source_manifest_sha256=source.manifest_sha256,
            locator=locator,
            text=text,
            score=None,
        )


def _scope(plan) -> str:
    s = plan.content.scope
    return f"{s.admission_year} 级{s.major} · {s.source_version}"


def _result(answer: str, ids: list[str], *, clarify: bool = False) -> dict:
    return dict(
        answer=answer,
        citation_ids=ids,
        mode="needs_info" if clarify else "evidence_only",
        stop_reason="model_not_configured",
        model_steps=0,
        usage_tokens=0,
    )


def study_answer(study: dict) -> str:
    lines = [f"按本次记录去重后，已明确通过 {study['credited_unique_total']} 学分。"]
    for state, label in [
        ("covered", "已覆盖"),
        ("not_covered", "未覆盖"),
        ("unknown", "暂时无法判断"),
    ]:
        names = []
        for r in study["rules"]:
            if r["state"] != state or r.get("kind") == "rollup":
                continue
            gap = r.get("gap_credits")
            suffix = f"（还差 {gap} 学分）" if gap and gap != "0" else ""
            names.append(r["path"][-1] + suffix)
        if names:
            lines.append(f"{label}的要求有 {len(names)} 项，包括" + "、".join(names[:4]) + "。")
    if not study.get("transcript_complete"):
        lines.append("你没有声明记录完整，未提供的课程仍需核实。")
    for reason in dict.fromkeys(d["reason"] for d in study.get("diagnostics", [])):
        lines.append(reason + "。")
    lines.append("核验只覆盖已建模的要求，不能据此认定毕业。")
    return "\n".join(lines)


async def explain(
    ctx: ToolContext, question: str, *, verified_comparison: bool = False
) -> dict | None:
    keys = list(ctx.plans)
    if not keys:
        return _result("请选择专业、入学年级和对应方案版本。", [], clarify=True)
    years = {int(y) for y in re.findall(r"(20\d\d)\s*级", question)}
    if years and years != {p.content.scope.admission_year for p in ctx.plans.values()}:
        return _result("问题中的年级与所选方案不一致，请重新选择对应入学年级。", [], clarify=True)
    if PERSONAL.search(question) or (ctx.study and re.search("进度|覆盖|还差|还缺|未修", question)):
        await ctx.execute("check_study_progress", "{}")
        if not ctx.study:
            return _result(
                "请登录后在「我的修读」核对课程，再点「带着结果继续提问」。", [], clarify=True
            )
        return _result(study_answer(ctx.study), [])

    if UNKNOWN.search(question) and not verified_comparison:
        if re.search("就业率|薪资|录取|排名|保研", question):
            return _result(
                "执行计划没有提供这些统计或政策，无法确认。请另查该届招生、就业或推免资料。", []
            )
        return _result(
            "仅凭执行计划无法确认。教材、考试和学分互认需另查教学大纲、考试安排或学校认定文件。", []
        )
    compare = verified_comparison or bool(COMPARE.search(question))
    if compare and len(keys) < 2:
        return _result("请再选择一个方案，才能比较专业之间的课程和培养要求。", [], clarify=True)
    codes = set(re.findall(r"(?<!\d)\d{6}(?!\d)", question))
    subject = question
    for selected in ctx.plans.values():
        major = selected.content.scope.major.removesuffix("[软件]")
        if f"《{major}》" not in subject and (compare or "专业" in subject or len(ctx.plans) > 1):
            subject = subject.replace(major, "")
    names = {
        e.course.name
        for p in ctx.plans.values()
        for e in p.content.courses
        if len(e.course.name) >= 2 and e.course.name in subject
    }
    names = {name for name in names if not any(name != other and name in other for other in names)}
    core = bool(CORE.search(question))
    minimum = bool(MINIMUM.search(question))
    sections = {
        r.path[-1]
        for p in ctx.plans.values()
        for r in p.content.rules
        if len(r.path) <= 2 and r.path[-1] in subject and "学分" in question
    }
    if not (names or codes or core or minimum or compare or sections):
        return None
    if len(names) + len(codes) > 4:
        return _result(
            "请每次指定至多四个课程名或课程号，完整清单可在专业比较中查看。", [], clarify=True
        )
    lines = []
    if compare:
        if not verified_comparison:
            await ctx.execute("compare_programs", json.dumps({"rule_version_ids": keys}))
        summary = ctx.artifacts["comparison"]
        count = len(summary["common_codes"])
        lines.append(f"完整清单中有 {count} 个共同课程号。同名或同号都不能直接认定为学分互认。")
        # Replace generic search snippets with exact rows for this answer.
        ctx.evidence.clear()
        ctx.traces[-1]["result"].pop("evidence_ids", None)
        ctx.traces[-1]["result"].pop("source_ids_by_version", None)
    for key, plan in ctx.plans.items():
        started = time.perf_counter()
        pages = _pages(ctx.sources[key].units)
        scope = _scope(plan)
        facts = []
        evidence = []
        if sections and not (codes or names):
            for r in plan.content.rules:
                if r.path[-1] in sections and _line(pages, r.locator) == r.evidence:
                    label = " / ".join(r.path)
                    amount = (
                        f"要求 {r.required_credits} 学分"
                        if r.required_credits is not None
                        else "原文标题未注明学分"
                    )
                    facts.append(f"{label}，{amount}。")
                    evidence.append((r.locator, r.evidence))
        if minimum or (compare and not (codes or names or sections)):
            loc = plan.content.minimum_locator
            row = _line(pages, loc)
            match = re.search(r"最低毕业学分\s+([0-9.]+)\s+授予学位", row)
            if match and match[1] == str(plan.content.minimum_credits):
                facts.append(f"毕业最低要求为 {match[1]} 学分。")
                evidence.append((loc, row))
        if not codes and not names and (core or compare) and not sections:
            courses = [e.course for e in plan.content.courses if "专业核心" in e.course.path]
        else:
            courses = [
                e.course
                for e in plan.content.courses
                if e.course.code in codes or e.course.name in names
            ]
        if not courses and (codes or names):
            facts.append("所选方案的课程清单未匹配到指定课程。")
        titles = []
        for c in courses:
            row = _line(pages, c.locator)
            expected = [
                c.code,
                c.name,
                str(c.credits),
                c.academic_year,
                str(c.semester),
                "",
                c.nature,
                c.category,
            ]
            if row.split("\t") != expected:
                facts.append("有课程未能核对原文行，请查看原件。")
                continue
            evidence.append((c.locator, row))
            if names or codes:
                facts.append(
                    f"《{c.name}》{c.code}，{c.nature} {c.credits} 学分，"
                    f"建议 {c.academic_year} 学年第 {c.semester} 学期修读。"
                )
            else:
                titles.append(c.name)
        if titles:
            facts.append("专业核心课包括" + "、".join(titles) + "。")
            if compare:
                unique = [
                    f"{c['name']}（{c['code']}）"
                    for c in summary["plans"][keys.index(key)]["core_courses"]
                    if c["only_core_here"] and c["name"] in titles
                ]
                if unique:
                    facts.append(
                        "从核心课看，可重点比较"
                        + "、".join(unique[:3])
                        + "（按课程号，仅本方案列为核心）。"
                    )
        elif not courses and core and not names and not codes and not sections:
            facts.append("未找到明确标注的专业核心课。")
        if not facts:
            facts.append("未能核对对应原文，请查看原件。")
        lines.append(scope + "，" + "".join(facts))
        _cite(ctx, key, evidence)
        ctx.traces.append(
            dict(
                tool="lookup_plan_rows",
                arguments={"rule_version_id": key},
                status="ok" if evidence else "no_evidence",
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                result={"verified_rows": len(evidence)},
            )
        )
    if compare and re.search("为什么|为何", question):
        lines.append("执行计划只能说明安排的差异，无法确认学校这样设置的原因。")
    if verified_comparison and re.search("互认|抵扣|替代", question):
        lines.append("没有学校的认定文件，无法确认是否互认。")
    return _result("\n".join(lines), list(ctx.evidence))
