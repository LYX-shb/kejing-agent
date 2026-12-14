"""Public, no-key acceptance and a bounded local load sample. No production claims."""

import argparse
import asyncio
import json
import platform
import re
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx


async def verify(base: str, requests: int, concurrency: int) -> dict:
    checks = []
    async with httpx.AsyncClient(base_url=base, timeout=15, follow_redirects=False) as client:
        for path in ["/health/live", "/health/ready", "/api/plans", "/api/chat/status"]:
            response = await client.get(path)
            assert response.status_code == 200, path
            checks.append(path)
        root = await client.get("/")
        assert root.status_code == 200 and "课径" in root.text
        asset = re.search(r'src="([^"]+/assets/[^"]+|/assets/[^"]+)"', root.text)
        assert asset and (await client.get(asset[1])).status_code == 200
        checks.append("built_frontend_and_asset")
        assert (await client.get("/api/studies")).status_code == 401
        assert (await client.get("/api/metrics")).status_code == 401
        checks.append("personal_and_metrics_require_login")
        plans = (await client.get("/api/plans")).json()
        demo = {p["scope"]["major"]: p for p in plans if p["scope"]["school"] == "课径演示学校"}
        assert {"演示软件工程", "演示数据科学"} <= demo.keys(), "Run seed_demo.py first"
        ids = [demo[m]["rule_version_id"] for m in ["演示软件工程", "演示数据科学"]]
        comparison = await client.post("/api/plans/compare", json={"rule_version_ids": ids})
        result = comparison.json()
        assert comparison.status_code == 200
        assert result["common_codes"] == ["000101", "010001", "100001"]
        assert {c["credits"] for c in result["same_code_differences"]["000101"]} == {"2", "3"}
        assert result["shared_code_is_equivalence"] is False
        checks.extend(
            ["complete_comparison", "same_code_credit_difference", "no_equivalence_claim"]
        )
        for identifier in ids:
            response = await client.get(
                f"/api/plans/{identifier}/search", params={"q": "程序设计基础", "top_k": 1}
            )
            data = response.json()
            assert response.status_code == 200 and data["evidence"]
            assert data["rule_version_id"] == identifier
            assert all(
                h["source_release_id"] == data["source_release_id"] and "page:" in h["locator"]
                for h in data["evidence"]
            )
        checks.append("search_scope_and_citation_locator")
        assert (
            await client.get(f"/api/plans/{ids[0]}/search", params={"q": "课程", "top_k": 11})
        ).status_code == 422
        checks.append("top_k_boundary")
        chat = await client.post(
            "/api/chat", json={"question": "比较这两个专业的课程区别", "rule_version_ids": ids}
        )
        answer = chat.json()["response"]
        assert (
            chat.status_code == 200
            and answer["artifacts"]["comparison"]["common_codes"] == result["common_codes"]
        )
        checks.append("chat_calls_deterministic_comparison")
        samples = []
        semaphore = asyncio.Semaphore(concurrency)

        async def one(index):
            async with semaphore:
                path = "/health/ready" if index % 3 == 0 else "/api/plans"
                started = time.perf_counter()
                response = await client.get(path)
                samples.append((response.status_code, 1000 * (time.perf_counter() - started)))

        start = time.perf_counter()
        await asyncio.gather(*(one(i) for i in range(requests)))
        elapsed = time.perf_counter() - start
    times = sorted(ms for _, ms in samples)
    status_counts = {
        str(code): sum(c == code for c, _ in samples) for code in sorted({c for c, _ in samples})
    }
    assert all(code == 200 for code, _ in samples), status_counts
    return {
        "run_at_utc": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "base_url": base,
        "checks_passed": checks,
        "model_quality_evaluated": False,
        "load_scope": "local ready + public catalog; not model or production capacity",
        "requests": requests,
        "concurrency": concurrency,
        "status_counts": status_counts,
        "elapsed_seconds": round(elapsed, 3),
        "requests_per_second": round(requests / elapsed, 2),
        "p50_ms": round(statistics.median(times), 2),
        "p95_ms": round(times[max(0, int(len(times) * 0.95) - 1)], 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--requests", type=int, choices=range(1, 501), default=100)
    parser.add_argument("--concurrency", type=int, choices=range(1, 17), default=4)
    parser.add_argument("--output", type=Path, default=Path(".local/delivery/smoke-load.json"))
    args = parser.parse_args()
    result = asyncio.run(verify(args.base, args.requests, args.concurrency))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Delivery verification failed (" + type(exc).__name__ + ").", file=sys.stderr)
        raise SystemExit(1) from None
