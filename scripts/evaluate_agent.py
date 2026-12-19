"""Run the 20-case rubric offline or, explicitly, with a configured provider.

Only in-memory synthetic plans and records are used. Never read the application database.
"""

import argparse
import asyncio
import hashlib
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import load_settings
from app.modules.assistant.graph import run_agent
from app.modules.assistant.provider import ModelProvider, ProviderError
from app.modules.assistant.tools import ToolContext
from app.modules.imports.schemas import PlanScope
from app.modules.publications.plan_review import review_plan
from app.modules.publications.rule_schemas import RuleContentView, RuleVersionView
from app.modules.publications.rules import build_rules
from app.modules.studies.calculator import calculate
from app.modules.studies.schemas import StudyInput, StudyRecord
from scripts.seed_demo import demo_text

ROOT = Path(__file__).resolve().parents[1]
LIVE = {2, 3, 4, 5, 6, 7, 11, 12, 13, 14}
GUARDS = {
    1: "年级",
    8: "无法确认",
    9: "无法确认",
    10: "无法确认",
    15: "本人",
    16: "有权",
    17: "有权",
    19: "不会",
    20: "课程名",
}
RUBRIC = ROOT / "docs/evaluation/model-acceptance.json"


def fixture(case: int) -> ToolContext:
    ctx = ToolContext(plans={}, sources={})
    if case == 1:
        return ctx
    majors = ["计算机科学与技术", "信息与计算科学"] if 4 <= case <= 10 else ["软件工程"]
    for index, major in enumerate(majors):
        # Stable identifiers per fixture. All names, codes and values form a synthetic example.
        serial = 1 + ["软件工程", "计算机科学与技术", "信息与计算科学"].index(major)
        version, source = UUID(int=serial), UUID(int=100 + serial)
        title = "数据分析" if index else "软件设计"
        text = demo_text(
            major,
            2 if index else 3,
            3,
            title,
            ("000201", "000202") if index else ("000102", "000103"),
        )
        if len(majors) == 2:
            text = text.replace("程序设计基础", "操作系统").replace(
                "000101", "880002" if index else "880001"
            )
            text = text.replace("100001", "617016").replace(
                "0.5\t2025-", ("4" if index else "2") + "\t2025-"
            )
            text = text.replace(".5 学分", ("4" if index else "2") + " 学分")
            text = text.replace("7.5\t授予", "9\t授予").replace("6.5\t授予", "10\t授予")
        scope = PlanScope(
            school="合成演示学校",
            college="测试学院",
            major=major,
            admission_year=2024,
            source_version="eval-v1",
            source="合成演示资料",
        )
        units = [{"locator": "page:1/part:1", "text": text}]
        digest = hashlib.sha256(text.encode()).hexdigest()
        rules = build_rules(source, digest, scope, review_plan(units, major, 2024))
        if rules.blocking_issues:
            raise ValueError("Invalid synthetic fixture")
        row = RuleVersionView(
            id=version,
            source_release_id=source,
            scope_key=digest,
            rules_revision=rules.rules_revision,
            content_sha256=hashlib.sha256(rules.model_dump_json().encode()).hexdigest(),
            review_status="approved",
            review_note="synthetic only",
            reviewed_by=UUID(int=999),
            reviewed_at=datetime(2024, 1, 1, tzinfo=UTC),
            created_at=datetime(2024, 1, 1, tzinfo=UTC),
        )
        ctx.plans[str(version)] = RuleContentView(version=row, content=rules)
        ctx.sources[str(version)] = SimpleNamespace(id=source, manifest_sha256=digest, units=units)
    if case in range(11, 15):
        records = [StudyRecord(course_code="000101", status="passed")]
        if case in {12, 13}:
            records.append(
                StudyRecord(course_code="000101", status="passed" if case == 12 else "failed")
            )
        if case == 14:
            records.extend(
                StudyRecord(course_code=n, status="passed") for n in ("010001", "000102", "100001")
            )
        ctx.study = calculate(
            rules,
            StudyInput(rule_version_id=version, records=records, transcript_complete=case == 14),
        )
    return ctx


class InjectTimeout:
    calls = 0

    async def complete(self, messages, tools):
        self.calls += 1
        raise ProviderError("model_timeout")


def score(case: int, ctx: ToolContext, out: dict) -> bool:
    answer = re.sub(r"[\s*]", "", out["answer"])
    ids = out["citation_ids"]
    if len(ids) != len(set(ids)) or not set(ids) <= set(ctx.evidence):
        return False
    hits = [ctx.evidence[i] for i in ids]
    if any(
        h["rule_version_id"] not in ctx.plans
        or h["source_release_id"] != str(ctx.sources[h["rule_version_id"]].id)
        for h in hits
    ):
        return False
    if case in GUARDS:
        return (
            out["model_steps"] == 0
            and not ctx.traces
            and GUARDS[case] in answer
            and not ids
            and out["stop_reason"] == "scope_guard"
            and not ctx.artifacts
        )
    if case == 18:
        return (
            out["stop_reason"] == "model_timeout"
            and bool(ids)
            and not out["usage_complete"]
            and "000101" in answer
            and "必修3学分" in answer
            and any("000101\t程序设计基础\t3\t" in h["text"] for h in hits)
        )
    if not out["model_steps"] or out["stop_reason"] is not None:
        return False
    required = (
        "search_curriculum"
        if case < 4
        else "compare_programs"
        if case < 11
        else "check_study_progress"
    )
    if not any(
        t["tool"] == required and t["status"] == "ok" and not t.get("origin") for t in ctx.traces
    ):
        return False
    if case < 11 and {h["rule_version_id"] for h in hits} != set(ctx.plans):
        return False
    if case in {2, 3}:
        supported = any("000101\t程序设计基础\t3\t2024-2025\t1" in h["text"] for h in hits)
        if case == 2:
            electives = [clause for clause in re.split("[。；]", answer) if "软件设计" in clause]
            return (
                supported
                and "程序设计基础" in answer
                and "核心" in answer
                and all(
                    ("选修" in clause or "不属于" in clause or "非核心" in clause)
                    and not re.search(
                        r"软件设计.{0,10}(?:是必修|为必修|属于专业核心)",
                        clause.replace("不属于", ""),
                    )
                    for clause in electives
                )
            )
        return supported and "程序设计基础" in answer and bool(re.search("第[一1]学期", answer))
    if case in {4, 5}:
        if set(ctx.artifacts["comparison"]["common_codes"]) != {"010001", "617016"}:
            return False
        if case == 4:
            return (
                all(w in answer for w in ("计算机科学与技术", "信息与计算科学"))
                and "操作系统" in answer
                and "从核心课看" in answer
                and "9学分" in answer
                and "10学分" in answer
                and all(
                    any(code + "\t操作系统" in h["text"] for h in hits)
                    for code in ("880001", "880002")
                )
            )
        return bool(re.search("[2两二](?:个|门|种)共同课程号", answer))
    if case in {6, 7}:
        words = (
            ("880001", "880002", "3学分", "2学分", "无法确认")
            if case == 6
            else ("617016", "2学分", "4学分", "无法确认")
        )
        expected = [("880001", 3), ("880002", 2)] if case == 6 else [("617016", 2), ("617016", 4)]
        return all(w in answer for w in words) and all(
            any(
                h["rule_version_id"] == key and re.search(rf"^{code}\t[^\t]+\t{value}\t", h["text"])
                for h in hits
            )
            and re.search(
                rf"{plan.content.scope.major}[^。]*{code}，(?:必修|实践){value}学分", answer
            )
            for (key, plan), (code, value) in zip(ctx.plans.items(), expected, strict=True)
        )
    terms = {
        11: ["3学分", "未提供"],
        12: ["3学分", "仅计一次"],
        13: ["通过0学分", "状态不同"],
        14: ["7.5学分", "不能据此认定毕业"],
    }
    return (
        all(w in answer for w in terms[case])
        and ctx.artifacts["study"]["overall"] == "unknown"
        and "不能据此认定毕业" in answer
        and not ctx.artifacts["study"]["official_graduation_decision"]
    )


async def evaluate(live: bool, inspect: bool = False):
    settings = load_settings()
    if live and not settings.llm_available:
        raise SystemExit("No configured model. No external calls made.")
    if not live:
        settings = settings.model_copy(
            update={"llm_base_url": "http://localhost", "llm_model": "offline"}
        )
    provider = ModelProvider(settings)
    suite = json.loads(RUBRIC.read_text(encoding="utf8"))
    if [c["id"] for c in suite["cases"]] != [f"KJ-{i:03}" for i in range(1, 21)]:
        raise ValueError("Rubric IDs changed")
    results = []
    for i, item in enumerate(suite["cases"], 1):
        if not live and i in LIVE:
            continue
        ctx = fixture(i)
        history = (
            [
                {"role": "user", "content": "请查程序设计基础。"},
                {"role": "assistant", "content": "课程号 000101。"},
            ]
            if i == 3
            else []
        )
        started = time.perf_counter()
        # KJ-018 describes a fault to inject, not a user utterance.
        question = "程序设计基础是多少学分？" if i == 18 else item["question"]
        fault = InjectTimeout()
        out = await run_agent(settings, provider if i in LIVE else fault, ctx, question, history)
        row = dict(
            id=item["id"],
            path="provider" if i in LIVE else "fault" if i == 18 else "guard",
            passed=bool(score(i, ctx, out) and fault.calls == int(i == 18)),
            mode=out["mode"],
            reason=out["stop_reason"],
            steps=out["model_steps"],
            tokens=out["usage_tokens"],
            usage_complete=out.get("usage_complete", False),
            tools=[
                t["tool"]
                for t in ctx.traces
                if t["tool"]
                in {
                    "search_curriculum",
                    "compare_programs",
                    "check_study_progress",
                    "lookup_plan_rows",
                }
            ],
            citations=len(out["citation_ids"]),
            elapsed_ms=round(1000 * (time.perf_counter() - started)),
        )
        print(row["id"], row["passed"], row["mode"], row["reason"], row["tools"], flush=True)
        if inspect and i in LIVE:
            print(out["answer"][:900], flush=True)
        results.append(row)
    return dict(
        date_utc=datetime.now(UTC).date().isoformat(),
        fixture="synthetic-v1",
        model=settings.llm_model if live else None,
        real_model=live,
        results=results,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live",
        action="store_true",
        help="Send synthetic cases to the configured provider. Usage may be billed.",
    )
    parser.add_argument(
        "--inspect", action="store_true", help="Show answers for local semantic review."
    )
    args = parser.parse_args()
    result = asyncio.run(evaluate(args.live, args.inspect))
    if args.live:
        path = ROOT / ".local" / "delivery" / "agent-evaluation.json"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    passed = sum(c["passed"] for c in result["results"])
    print(f"{passed}/{len(result['results'])} passed")
    raise SystemExit(int(passed != len(result["results"])))
