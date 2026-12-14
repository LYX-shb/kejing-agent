"""Bounded, process-local HTTP histogram. Never use raw URLs or user IDs as labels."""

from threading import Lock

from fastapi import APIRouter, Request

from app.modules.identity.dependencies import AdminDep

BOUNDS = (10, 50, 100, 250, 500, 1000, 3000, 10000)
router = APIRouter(tags=["operations"])


class HttpMetrics:
    def __init__(self) -> None:
        self._rows: dict[tuple[str, str, int], dict] = {}
        self._lock = Lock()

    def observe(self, method: str, route: str, status: int, duration_ms: float) -> None:
        # Route templates are application-owned; unknown methods collapse to OTHER.
        method = (
            method
            if method in {"GET", "POST", "PATCH", "DELETE", "PUT", "OPTIONS", "HEAD"}
            else "OTHER"
        )
        with self._lock:
            row = self._rows.setdefault(
                (method, route, status),
                {"count": 0, "sum_ms": 0.0, "buckets": [0] * (len(BOUNDS) + 1)},
            )
            row["count"] += 1
            row["sum_ms"] += duration_ms
            index = next((i for i, limit in enumerate(BOUNDS) if duration_ms <= limit), len(BOUNDS))
            row["buckets"][index] += 1

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "scope": "process_since_start",
                "duration_bucket_upper_ms": [*BOUNDS, "+Inf"],
                "bucket_semantics": "non_cumulative",
                "requests": [
                    dict(
                        method=method,
                        route=route,
                        status=status,
                        count=value["count"],
                        sum_ms=round(value["sum_ms"], 2),
                        buckets=list(value["buckets"]),
                    )
                    for (method, route, status), value in sorted(self._rows.items())
                ],
            }


@router.get("/api/metrics")
async def metrics(request: Request, principal: AdminDep) -> dict:
    return request.app.state.http_metrics.snapshot()
