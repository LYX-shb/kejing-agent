import asyncio
from unittest.mock import patch

import httpx
import pytest

from app.metrics import HttpMetrics
from app.modules.assistant.graph import run_agent
from app.modules.assistant.provider import ModelProvider, ProviderError
from tests.api.test_assistant import ScriptedProvider, context, settings


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("reject", "provider_rejected"),
        ("invalid", "invalid_model_response"),
        ("large", "provider_response_limit"),
        ("timeout", "model_timeout"),
        ("redirect", "provider_rejected"),
        ("limit", "provider_rate_limited"),
        ("echo", "invalid_model_response"),
        ("malformed_usage", "invalid_model_response"),
    ],
)
def test_provider_bounds_and_safe_failures(kind, expected):
    def respond(request):
        if kind == "limit":
            return httpx.Response(429)
        if kind == "echo":
            return httpx.Response(
                200, json={"choices": [{"message": {"content": request.headers["Authorization"]}}]}
            )
        if kind == "malformed_usage":
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "ok"}}], "usage": "bad"}
            )
        if kind == "timeout":
            raise httpx.ReadTimeout("sensitive request body")
        if kind == "reject":
            return httpx.Response(401, text="sensitive provider body")
        if kind == "redirect":
            return httpx.Response(302, headers={"Location": "https://untrusted.invalid"})
        if kind == "large":
            return httpx.Response(200, content=b"x" * (256 * 1024 + 1))
        return httpx.Response(200, json={"choices": [{"message": {"content": 123}}]})

    real = httpx.AsyncClient
    with patch(
        "app.modules.assistant.provider.httpx.AsyncClient",
        side_effect=lambda **kwargs: real(transport=httpx.MockTransport(respond), **kwargs),
    ):
        with pytest.raises(ProviderError, match=expected) as error:
            asyncio.run(ModelProvider(settings()).complete([], []))
    assert "sensitive" not in str(error.value)


def test_partial_failure_preserves_measured_usage_and_evidence():
    ctx = context()
    first = ScriptedProvider(ctx)

    class FailsAfterTool:
        async def complete(self, messages, tools):
            if first.calls:
                raise ProviderError("model_timeout")
            return await first.complete(messages, tools)

    result = asyncio.run(run_agent(settings(), FailsAfterTool(), ctx, "数据库系统"))
    assert result["mode"] == "evidence_only" and result["stop_reason"] == "model_timeout"
    assert result["usage_tokens"] == 13 and result["model_steps"] == 1
    assert result["usage_complete"] is False
    assert result["citation_ids"]


def test_metrics_use_non_cumulative_buckets_and_snapshot_copy():
    metrics = HttpMetrics()
    for duration in [5, 25, 300, 12000]:
        metrics.observe("GET", "/api/plans/{version_id}", 200, duration)
    data = metrics.snapshot()
    row = data["requests"][0]
    assert row["count"] == sum(row["buckets"]) == 4
    assert row["sum_ms"] == 12330
    row["buckets"][0] = 999
    assert metrics.snapshot()["requests"][0]["buckets"][0] == 1


def test_provider_missing_usage_is_unknown_not_zero_cost():
    real = httpx.AsyncClient
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200, json={"choices": [{"message": {"role": "assistant", "content": "hello"}}]}
        )
    )
    with patch(
        "app.modules.assistant.provider.httpx.AsyncClient",
        side_effect=lambda **kwargs: real(transport=transport, **kwargs),
    ):
        _, usage = asyncio.run(ModelProvider(settings()).complete([], []))
    assert usage is None
