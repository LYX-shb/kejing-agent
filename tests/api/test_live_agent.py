import asyncio
import json

import pytest

from app.modules.assistant.graph import run_agent
from app.modules.assistant.guardrails import validate_answer
from app.modules.assistant.plan_answers import explain
from app.modules.assistant.provider import AssistantMessage, ProviderError
from app.modules.assistant.schemas import FinalAnswer
from scripts.evaluate_agent import fixture, score
from tests.api.test_assistant import ScriptedProvider, context, settings
from tests.api.test_plan_answers import two_versions


class Unavailable:
    async def complete(self, messages, tools):
        raise ProviderError("model_timeout")


def test_first_request_timeout_still_returns_verified_rows():
    ctx = two_versions()
    result = asyncio.run(run_agent(settings(), Unavailable(), ctx, "操作系统几学分？"))
    assert result["stop_reason"] == "model_timeout"
    assert result["usage_complete"] is False
    assert len(result["citation_ids"]) == 2
    assert "611251" in result["answer"] and "611249" in result["answer"]


def test_unreviewed_source_never_sent_to_model():
    ctx = two_versions()
    next(iter(ctx.plans.values())).version.review_status = "pending"
    provider = ScriptedProvider(ctx)
    out = asyncio.run(run_agent(settings(), provider, ctx, "操作系统多少学分？"))
    assert not provider.calls
    assert out["stop_reason"] == "local_preview"
    assert "611251" in out["answer"]


@pytest.mark.parametrize("question", ["2026级学分要求", "这门课呢？", "我的学分够吗？"])
def test_missing_scope_or_snapshot_clarifies_without_billing(question):
    ctx = context()
    provider = ScriptedProvider(ctx)
    out = asyncio.run(run_agent(settings(), provider, ctx, question))
    assert out["mode"] == "needs_info" and not provider.calls


def test_partial_comparison_must_not_masquerade_as_full_result():
    ctx = two_versions()
    provider = ScriptedProvider(ctx)
    out = asyncio.run(run_agent(settings(), provider, ctx, "比较这两个专业"))
    assert out["mode"] == "evidence_only"
    assert out["stop_reason"] == "missing_comparison"
    assert "comparison" in ctx.artifacts


def test_invented_credit_despite_real_citation_falls_back():
    ctx = context()
    first = ScriptedProvider(ctx)

    class Invented:
        async def complete(self, messages, tools):
            if not first.calls:
                return await first.complete(messages, tools)
            return AssistantMessage(
                content=json.dumps(
                    {"answer": "数据库系统为 99 学分", "citation_ids": list(ctx.evidence)}
                )
            ), 12

    out = asyncio.run(run_agent(settings(), Invented(), ctx, "数据库系统"))
    assert out["mode"] == "evidence_only" and "99" not in out["answer"]
    assert out["usage_tokens"] == 25


def test_declared_budget_stops_before_replaying_model():
    ctx = context()
    provider = ScriptedProvider(ctx)
    out = asyncio.run(run_agent(settings(agent_token_budget=10), provider, ctx, "数据库系统"))
    assert out["stop_reason"] == "token_budget"
    assert provider.calls == 1 and out["usage_tokens"] == 13


def test_unknown_usage_prevents_another_paid_step():
    ctx = context()
    first = ScriptedProvider(ctx)

    class Unknown:
        async def complete(self, messages, tools):
            message, _ = await first.complete(messages, tools)
            return message, None

    out = asyncio.run(run_agent(settings(), Unknown(), ctx, "数据库系统"))
    assert first.calls == 1 and out["usage_complete"] is False
    assert out["stop_reason"] == "usage_unknown" and out["citation_ids"]


def test_wrong_credit_borrowed_from_another_course_is_rejected():
    ctx = fixture(2)
    key = next(iter(ctx.plans))
    asyncio.run(
        ctx.execute(
            "search_curriculum", json.dumps({"rule_version_id": key, "query": "程序设计基础"})
        )
    )
    assert any("大学英语\t1" in hit["text"] for hit in ctx.evidence.values())
    data = FinalAnswer(answer="000101 是 1 学分", citation_ids=list(ctx.evidence))
    assert validate_answer(ctx, "程序设计基础", data) == "unsupported_credit"


@pytest.mark.parametrize("case", [4, 5, 6, 7])
def test_comparison_scoring_and_reversed_model_order(case):
    ctx = fixture(case)
    keys = list(ctx.plans)
    asyncio.run(ctx.execute("compare_programs", json.dumps({"rule_version_ids": keys[::-1]})))
    assert [p["rule_version_id"] for p in ctx.artifacts["comparison"]["plans"]] == keys
    questions = {
        4: "比较两个专业",
        5: "共同课程多少个",
        6: "操作系统能互认吗",
        7: "为什么617016不同",
    }
    result = asyncio.run(explain(ctx, questions[case], verified_comparison=True))
    result.update(model_steps=1, stop_reason=None, mode="verified_comparison")
    assert score(case, ctx, result)
    if case == 5:
        result["answer"] = "2 个专业，3 个共同课程号"
    elif case == 4:
        result["answer"] = result["answer"].replace("9 学分", "10 学分")
    else:
        result["answer"] = (
            result["answer"]
            .replace("计算机科学与技术", "错位")
            .replace("信息与计算科学", "计算机科学与技术")
            .replace("错位", "信息与计算科学")
        )
    assert not score(case, ctx, result)


def test_subset_of_selected_plans_is_rejected():
    ctx = fixture(4)
    ctx.plans.update(fixture(2).plans)
    out = asyncio.run(
        ctx.execute("compare_programs", json.dumps({"rule_version_ids": list(ctx.plans)[:2]}))
    )
    assert out["reason"] == "outside_pinned_scope" and not ctx.artifacts
