"""Zero-external-binary asyncio + httpx concurrent load runner for Sentinel SUT."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REPORT_PATH = REPO_ROOT / "reports" / "perf_summary.json"


def percentile(sorted_values: list[float], pct: float) -> float:
    """Calculate percentile using linear interpolation on a sorted list."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return round(sorted_values[low], 2)
    weight = rank - low
    return round(sorted_values[low] * (1.0 - weight) + sorted_values[high] * weight, 2)


async def is_sut_healthy(base_url: str) -> bool:
    """Return True if the target SUT responds HTTP 200 on /health."""
    try:
        async with httpx.AsyncClient(base_url=base_url, timeout=2.0) as client:
            resp = await client.get("/health")
            return resp.status_code == 200
    except Exception:
        return False


def start_ephemeral_sut(port: int) -> subprocess.Popen[str]:
    """Start uvicorn SUT in a subprocess with an isolated load-test DB."""
    env = os.environ.copy()
    env["CHAOS_MODE"] = "none"
    env.setdefault("SENTINEL_DB_PATH", str(REPO_ROOT / "data" / "perf_sentinel.db"))
    env.setdefault("SENTINEL_LOG_PATH", str(REPO_ROOT / "logs" / "perf_app.jsonl"))
    return subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "sut.app:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )


async def wait_for_sut(base_url: str, timeout_s: float = 15.0) -> None:
    """Wait until the SUT /health endpoint is ready."""
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        if await is_sut_healthy(base_url):
            return
        await asyncio.sleep(0.25)
    raise TimeoutError(f"SUT at {base_url} did not become healthy within {timeout_s}s")


async def virtual_user_session(
    vu_id: int,
    iterations: int,
    client: httpx.AsyncClient,
    records: list[dict[str, Any]],
) -> None:
    """Simulate a single concurrent user running login -> browse -> book -> cancel cycles."""
    # Stagger virtual-user ramp-up slightly to reflect realistic concurrent arrival
    await asyncio.sleep(vu_id * 0.015)

    async def timed_call(label: str, method: str, path: str, expected: int, **kwargs: Any) -> httpx.Response | None:
        t0 = time.perf_counter()
        ok = False
        status_code = 0
        resp: httpx.Response | None = None
        try:
            resp = await client.request(method, path, **kwargs)
            status_code = resp.status_code
            ok = status_code == expected
        except Exception:
            ok = False
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        records.append({"endpoint": label, "latency_ms": elapsed_ms, "ok": ok, "status_code": status_code})
        return resp

    login_resp = await timed_call(
        "POST /api/auth/login",
        "POST",
        "/api/auth/login",
        200,
        json={"username": "alice", "password": "SentinelPass123!"},
    )
    if login_resp is None or login_resp.status_code != 200:
        return

    token = login_resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    for iteration in range(iterations):
        await timed_call("GET /api/items", "GET", "/api/items?available_only=true", 200, headers=headers)

        # Distribute across items 1..5 (18-40 seats each) so 20 VUs never contend for 0-stock
        item_id = (vu_id % 5) + 1
        create_resp = await timed_call(
            "POST /api/bookings",
            "POST",
            "/api/bookings",
            201,
            headers=headers,
            json={
                "item_id": item_id,
                "seats": 1,
                "passenger_name": f"LoadUser {vu_id}-{iteration}",
            },
        )

        if create_resp is not None and create_resp.status_code == 201:
            booking_id = create_resp.json()["id"]
            await timed_call(
                "DELETE /api/bookings/{id}",
                "DELETE",
                f"/api/bookings/{booking_id}",
                200,
                headers=headers,
            )


async def run_load_test(
    base_url: str,
    concurrency: int,
    iterations: int,
    p95_sla_ms: float,
    max_error_rate_pct: float,
) -> dict[str, Any]:
    """Execute concurrent virtual users and compute SLA metrics."""
    ephemeral_proc: subprocess.Popen[str] | None = None
    if not await is_sut_healthy(base_url):
        port = int(base_url.rsplit(":", 1)[-1].split("/")[0])
        ephemeral_proc = start_ephemeral_sut(port)
        await wait_for_sut(base_url)

    records: list[dict[str, Any]] = []
    limits = httpx.Limits(max_connections=concurrency * 2, max_keepalive_connections=concurrency)
    start_wall = time.perf_counter()

    try:
        async with httpx.AsyncClient(base_url=base_url, timeout=10.0, limits=limits) as client:
            tasks = [virtual_user_session(vu, iterations, client, records) for vu in range(concurrency)]
            await asyncio.gather(*tasks)
    finally:
        if ephemeral_proc is not None:
            ephemeral_proc.terminate()
            try:
                ephemeral_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                ephemeral_proc.kill()

    total_duration_s = max(time.perf_counter() - start_wall, 0.001)
    latencies = sorted(r["latency_ms"] for r in records)
    total_requests = len(records)
    failed_requests = sum(1 for r in records if not r["ok"])
    error_rate_pct = round((failed_requests / total_requests) * 100.0, 2) if total_requests else 100.0
    rps = round(total_requests / total_duration_s, 2)

    p50_ms = percentile(latencies, 50)
    p95_ms = percentile(latencies, 95)
    p99_ms = percentile(latencies, 99)
    mean_ms = round(sum(latencies) / total_requests, 2) if total_requests else 0.0
    min_ms = round(latencies[0], 2) if latencies else 0.0
    max_ms = round(latencies[-1], 2) if latencies else 0.0

    by_endpoint_raw: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        by_endpoint_raw[rec["endpoint"]].append(rec)

    endpoints_summary: dict[str, Any] = {}
    for endpoint, items in sorted(by_endpoint_raw.items()):
        ep_lats = sorted(i["latency_ms"] for i in items)
        ep_fails = sum(1 for i in items if not i["ok"])
        endpoints_summary[endpoint] = {
            "count": len(items),
            "failed": ep_fails,
            "p50_ms": percentile(ep_lats, 50),
            "p95_ms": percentile(ep_lats, 95),
            "p99_ms": percentile(ep_lats, 99),
        }

    sla_passed = p95_ms <= p95_sla_ms and error_rate_pct <= max_error_rate_pct and total_requests >= 100

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "target_url": base_url,
        "virtual_users": concurrency,
        "iterations_per_vu": iterations,
        "total_requests": total_requests,
        "failed_requests": failed_requests,
        "error_rate_pct": error_rate_pct,
        "duration_s": round(total_duration_s, 3),
        "rps": rps,
        "latency_ms": {
            "min": min_ms,
            "mean": mean_ms,
            "p50": p50_ms,
            "p95": p95_ms,
            "p99": p99_ms,
            "max": max_ms,
        },
        "sla": {
            "p95_threshold_ms": p95_sla_ms,
            "max_error_rate_pct": max_error_rate_pct,
            "passed": sla_passed,
        },
        "endpoints": endpoints_summary,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run concurrent Python load check against Sentinel SUT.")
    parser.add_argument("--base-url", default=os.environ.get("BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--vus", type=int, default=20, help="Number of concurrent virtual users")
    parser.add_argument("--iterations", type=int, default=3, help="Browse+book+cancel iterations per VU")
    parser.add_argument("--p95-sla-ms", type=float, default=250.0)
    parser.add_argument("--max-error-rate-pct", type=float, default=1.0)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT_PATH)
    args = parser.parse_args()

    summary = asyncio.run(
        run_load_test(
            base_url=args.base_url,
            concurrency=args.vus,
            iterations=args.iterations,
            p95_sla_ms=args.p95_sla_ms,
            max_error_rate_pct=args.max_error_rate_pct,
        )
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(
        f"Load Check Summary: {summary['total_requests']} reqs | "
        f"RPS={summary['rps']} | p50={summary['latency_ms']['p50']}ms | "
        f"p95={summary['latency_ms']['p95']}ms | p99={summary['latency_ms']['p99']}ms | "
        f"err={summary['error_rate_pct']}% | SLA={'PASS' if summary['sla']['passed'] else 'FAIL'}"
    )
    return 0 if summary["sla"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
