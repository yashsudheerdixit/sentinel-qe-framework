"""Controlled Chaos Fault-Injection & Agentic RCA End-to-End Verification CLI."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from ai_qe.triage_agent import render_rca_markdown, run_triage_pipeline
from sut.db import init_db

REPO_ROOT = Path(__file__).resolve().parent.parent
CHAOS_PORT = int(os.environ.get("CHAOS_SUT_PORT", "8009"))
CHAOS_DB_PATH = REPO_ROOT / "data" / "chaos_sentinel.db"
CHAOS_LOG_PATH = REPO_ROOT / "logs" / "chaos_app.jsonl"
CHAOS_PW_JSON = REPO_ROOT / "reports" / "chaos-playwright-results.json"


def _resolve_npx() -> str:
    if os.name == "nt":
        found = shutil.which("npx.cmd") or shutil.which("npx")
        return found or "npx.cmd"
    return shutil.which("npx") or "npx"


def _wait_for_health(base_url: str, timeout_s: float = 15.0) -> None:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        try:
            r = httpx.get(f"{base_url}/health", timeout=2.0)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.25)
    raise TimeoutError(f"Chaos SUT did not start on {base_url} within {timeout_s}s")


def _run_chaos_scenario(chaos_mode: str, expected_classification: str) -> dict[str, Any]:
    """Spin up SUT in chaos_mode, run targeted Playwright check, and triage the caught bug."""
    if CHAOS_LOG_PATH.exists():
        CHAOS_LOG_PATH.unlink()
    if CHAOS_PW_JSON.exists():
        CHAOS_PW_JSON.unlink()
    init_db(CHAOS_DB_PATH, reset=True)

    base_url = f"http://127.0.0.1:{CHAOS_PORT}"
    env = os.environ.copy()
    env["CHAOS_MODE"] = chaos_mode
    env["SENTINEL_DB_PATH"] = str(CHAOS_DB_PATH)
    env["SENTINEL_LOG_PATH"] = str(CHAOS_LOG_PATH)

    sut_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "sut.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(CHAOS_PORT),
            "--log-level",
            "warning",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        text=True,
    )

    try:
        _wait_for_health(base_url)

        pw_env = env.copy()
        pw_env["SKIP_WEBSERVER"] = "1"
        pw_env["BASE_URL"] = base_url
        pw_env["SUT_PORT"] = str(CHAOS_PORT)
        pw_env["PLAYWRIGHT_JSON_OUTPUT_NAME"] = str(CHAOS_PW_JSON)

        npx_bin = _resolve_npx()
        pw_proc = subprocess.run(
            [
                npx_bin,
                "playwright",
                "test",
                "tests/api/bookings-api.spec.ts",
                "--grep",
                "atomic DB inventory",
                "--project=chromium",
            ],
            cwd=str(REPO_ROOT),
            env=pw_env,
            capture_output=True,
            text=True,
            check=False,
        )

        if pw_proc.returncode == 0:
            raise RuntimeError(
                f"Expected Playwright test to catch fault in chaos_mode='{chaos_mode}', but it passed!"
            )

        triage_report = run_triage_pipeline(CHAOS_PW_JSON, CHAOS_LOG_PATH, CHAOS_DB_PATH)
        incidents = triage_report.get("incidents", [])
        if not incidents:
            raise RuntimeError(f"Triage agent found 0 incidents for chaos_mode='{chaos_mode}'")

        primary = incidents[0]
        actual_class = primary["classification"]
        if actual_class != expected_classification:
            raise AssertionError(
                f"Chaos mode '{chaos_mode}' expected classification '{expected_classification}', got '{actual_class}'"
            )

        return {
            "chaos_mode": chaos_mode,
            "expected_classification": expected_classification,
            "actual_classification": actual_class,
            "verified": True,
            "playwright_exit_code": pw_proc.returncode,
            "incident": primary,
        }
    finally:
        sut_proc.terminate()
        try:
            sut_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            sut_proc.kill()


def main() -> int:
    scenarios = [
        ("db_inventory_leak", "DB_INTEGRITY_BUG"),
        ("checkout_500", "BACKEND_500_REGRESSION"),
    ]

    results: list[dict[str, Any]] = []
    all_incidents: list[dict[str, Any]] = []

    for mode, expected_cls in scenarios:
        print(f"[Chaos Demo] Running fault-injection scenario: {mode} ...")
        res = _run_chaos_scenario(mode, expected_cls)
        results.append(res)
        all_incidents.append(res["incident"])
        print(
            f"[Chaos Demo] Caught & diagnosed '{mode}' -> "
            f"{res['actual_classification']} ({res['incident']['severity']}) | "
            f"X-Request-ID={res['incident']['correlation']['primary_request_id']}"
        )

    demo_artifact = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scenarios_verified": len(results),
        "all_verified": all(r["verified"] for r in results),
        "scenarios": results,
    }

    combined_rca = {
        "generated_at": demo_artifact["generated_at"],
        "results_source": "chaos_demo_suite",
        "log_source": str(CHAOS_LOG_PATH),
        "total_failures_triaged": len(all_incidents),
        "triage_mode": all_incidents[0]["triage_mode"] if all_incidents else "deterministic_rules",
        "incidents": all_incidents,
    }

    reports_dir = REPO_ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "chaos_rca_demo.json").write_text(json.dumps(demo_artifact, indent=2), encoding="utf-8")
    (reports_dir / "ai_rca_report.json").write_text(json.dumps(combined_rca, indent=2), encoding="utf-8")
    (reports_dir / "ai_rca_report.md").write_text(render_rca_markdown(combined_rca), encoding="utf-8")

    print("Chaos RCA demo artifacts saved to reports/chaos_rca_demo.json and reports/ai_rca_report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
