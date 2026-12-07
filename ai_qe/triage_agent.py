"""Multi-Tool Agentic AI Failure Triage & Root-Cause Analysis (RCA) Engine."""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from sut.db_query import run_db_integrity_checks

REPO_ROOT = Path(__file__).resolve().parent.parent
REQUEST_ID_PATTERN = re.compile(r"\breq-[a-f0-9]{6,}\b")

ROOT_CAUSE_CLASSES = (
    "BACKEND_500_REGRESSION",
    "DB_INTEGRITY_BUG",
    "API_CONTRACT_MISMATCH",
    "FLAKY_LOCATOR",
    "AUTH_FAILURE",
)


def _walk_playwright_specs(suite: dict[str, Any], parent_titles: list[str] | None = None) -> list[dict[str, Any]]:
    """Recursively flatten Playwright JSON report suites into test entries."""
    items: list[dict[str, Any]] = []
    titles = list(parent_titles or [])
    suite_title = suite.get("title")
    if suite_title:
        titles.append(suite_title)

    for spec in suite.get("specs", []):
        spec_title = spec.get("title", "")
        full_title = " > ".join([*titles, spec_title]) if titles else spec_title
        for test_entry in spec.get("tests", []):
            items.append(
                {
                    "title": spec_title,
                    "full_title": full_title,
                    "file": spec.get("file", ""),
                    "line": spec.get("line", 0),
                    "project": test_entry.get("projectName", "default"),
                    "status": test_entry.get("status", ""),
                    "annotations": test_entry.get("annotations", []),
                    "results": test_entry.get("results", []),
                }
            )

    for child in suite.get("suites", []):
        items.extend(_walk_playwright_specs(child, titles))
    return items


def extract_failed_tests(results_json_path: Path) -> list[dict[str, Any]]:
    """Load Playwright JSON report and return failed/timedOut test records."""
    if not results_json_path.exists():
        return []
    payload = json.loads(results_json_path.read_text(encoding="utf-8"))
    all_entries: list[dict[str, Any]] = []
    for suite in payload.get("suites", []):
        all_entries.extend(_walk_playwright_specs(suite))

    failed: list[dict[str, Any]] = []
    for entry in all_entries:
        results = entry.get("results", [])
        is_failed = entry.get("status") in ("unexpected", "flaky") or any(
            r.get("status") in ("failed", "timedOut", "interrupted") for r in results
        )
        if is_failed:
            failed.append(entry)
    return failed


def inspect_test_failure(failed_entry: dict[str, Any]) -> dict[str, Any]:
    """Tool 1: Extract test name, assertion error, file/line, and captured X-Request-IDs."""
    results = failed_entry.get("results", [])
    latest = results[-1] if results else {}
    errors = latest.get("errors", [])
    error_messages = [str(e.get("message", "")) for e in errors if e.get("message")]
    if not error_messages and latest.get("error", {}).get("message"):
        error_messages.append(str(latest["error"]["message"]))
    combined_error = "\n".join(error_messages).strip() or "Unknown assertion failure"

    request_ids: list[str] = []
    for ann in failed_entry.get("annotations", []):
        if ann.get("type") == "x-request-id" and ann.get("description"):
            for part in str(ann["description"]).split(","):
                cleaned = part.strip()
                if cleaned and cleaned not in request_ids:
                    request_ids.append(cleaned)

    for match in REQUEST_ID_PATTERN.findall(combined_error):
        if match not in request_ids:
            request_ids.append(match)

    return {
        "test_name": failed_entry.get("title", "unknown"),
        "full_title": failed_entry.get("full_title", "unknown"),
        "project": failed_entry.get("project", "chromium"),
        "file": failed_entry.get("file", ""),
        "line": failed_entry.get("line", 0),
        "status": latest.get("status", failed_entry.get("status", "failed")),
        "duration_ms": latest.get("duration", 0),
        "error_message": combined_error,
        "request_ids": request_ids,
    }


def correlate_server_logs(log_path: Path, request_ids: list[str]) -> dict[str, Any]:
    """Tool 2: Search structured JSONL logs for matching X-Request-IDs and server errors."""
    if not log_path.exists():
        return {
            "log_file": str(log_path),
            "matched_entries": [],
            "error_entries": [],
            "detected_chaos_modes": [],
        }

    records: list[dict[str, Any]] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    req_set = set(request_ids)
    matched = [r for r in records if r.get("request_id") in req_set] if req_set else []
    error_entries = [
        r
        for r in (matched if matched else records[-40:])
        if r.get("level") in ("ERROR", "WARNING") or int(r.get("status_code") or 200) >= 500
    ]
    chaos_modes = sorted(
        {
            str(r.get("chaos_mode"))
            for r in (matched or error_entries)
            if r.get("chaos_mode") and r.get("chaos_mode") != "none"
        }
    )

    return {
        "log_file": str(log_path),
        "matched_entries": matched[-15:],
        "error_entries": error_entries[-10:],
        "detected_chaos_modes": chaos_modes,
    }


def inspect_database_state(db_path: Path | None = None) -> dict[str, Any]:
    """Tool 3: Execute read-only SQLite consistency checks."""
    if db_path is not None and not db_path.exists():
        return {"healthy": True, "anomalies": [], "note": f"DB file not found at {db_path}"}
    return run_db_integrity_checks(db_path)


def _deterministic_classification(
    failure_ctx: dict[str, Any],
    log_ctx: dict[str, Any],
    db_ctx: dict[str, Any],
) -> tuple[str, str, str, list[str]]:
    """Deterministically classify failure into a canonical root-cause category and severity."""
    err = failure_ctx["error_message"].lower()
    log_blob = json.dumps(log_ctx).lower()
    anomalies = db_ctx.get("anomalies", [])

    has_500 = (
        "status 500" in err
        or "tobe(201)" in err and "received: 500" in err
        or "checkout_500" in log_blob
        or any(int(e.get("status_code") or 0) >= 500 for e in log_ctx.get("error_entries", []))
    )
    has_db_bug = (
        not db_ctx.get("healthy", True)
        or "db_inventory_leak" in log_blob
        or ("available_seats" in err and "expected:" in err)
        or "db integrity" in err
    )
    has_auth = (
        "401" in err
        or "403" in err
        or "unauthorized" in err
        or "authentication token" in err
    )
    has_locator = (
        "locator" in err
        or "waiting for getbytestid" in err
        or "timeout" in err and "exceeded" in err
        or "strict mode violation" in err
    )

    if has_500:
        return (
            "BACKEND_500_REGRESSION",
            "CRITICAL",
            "Checkout/reservation endpoint returned HTTP 500 due to an unhandled server exception or downstream settlement failure.",
            [
                "Inspect exception stack trace in logs/app.jsonl correlated via X-Request-ID.",
                "Verify CHAOS_MODE / settlement dependency health and add circuit-breaker + regression test.",
            ],
        )
    if has_db_bug:
        anomaly_text = "; ".join(anomalies) if anomalies else "Inventory seat decrement did not persist atomically."
        return (
            "DB_INTEGRITY_BUG",
            "CRITICAL",
            f"SQLite persistence consistency violated after booking transaction: {anomaly_text}",
            [
                "Audit BEGIN IMMEDIATE transaction in sut/app.py create_booking() to ensure inventory_items.available_seats updates atomically with bookings insert.",
                "Reconcile affected inventory_items rows and verify audit_logs parity.",
            ],
        )
    if has_auth:
        return (
            "AUTH_FAILURE",
            "HIGH",
            "Protected endpoint or UI flow failed authentication/JWT validation.",
            [
                "Verify JWT secret alignment, token expiration window, and Authorization header forwarding.",
            ],
        )
    if has_locator:
        return (
            "FLAKY_LOCATOR",
            "MEDIUM",
            "Playwright UI locator timed out or matched an unexpected DOM state.",
            [
                "Inspect trace/screenshot artifact and stabilize data-testid selector or async render wait.",
            ],
        )
    return (
        "API_CONTRACT_MISMATCH",
        "HIGH",
        "API response payload or HTTP status deviated from Zod/OpenAPI contract expectations.",
        [
            "Compare FastAPI response model against Zod schema in tests/api/bookings-api.spec.ts.",
        ],
    )


def _try_llm_enrichment(
    classification: str,
    severity: str,
    failure_ctx: dict[str, Any],
    log_ctx: dict[str, Any],
    db_ctx: dict[str, Any],
) -> tuple[str, str | None]:
    """Optionally enrich RCA summary using GEMINI_API_KEY or GROQ_API_KEY; return (mode, summary)."""
    prompt = (
        "You are a Principal SDET writing a concise 3-sentence Jira Root Cause Analysis.\n"
        f"Classification: {classification} ({severity})\n"
        f"Test: {failure_ctx['full_title']}\n"
        f"Error: {failure_ctx['error_message'][:500]}\n"
        f"Chaos Modes in Logs: {log_ctx.get('detected_chaos_modes')}\n"
        f"DB Healthy: {db_ctx.get('healthy')}, Anomalies: {db_ctx.get('anomalies')}\n"
        "Respond with a concise technical root-cause paragraph."
    )

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
            resp = httpx.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=10.0,
            )
            if resp.status_code == 200:
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text:
                    return "live_llm_gemini", text
        except Exception:
            pass

    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    if groq_key:
        try:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.1,
                },
                timeout=10.0,
            )
            if resp.status_code == 200:
                text = resp.json()["choices"][0]["message"]["content"].strip()
                if text:
                    return "live_llm_groq", text
        except Exception:
            pass

    return "deterministic_rules", None


def classify_and_synthesize(
    failure_ctx: dict[str, Any],
    log_ctx: dict[str, Any],
    db_ctx: dict[str, Any],
) -> dict[str, Any]:
    """Tool 4: Classify root cause, estimate risk, and synthesize a Jira-ready RCA ticket."""
    classification, severity, det_summary, recommendations = _deterministic_classification(
        failure_ctx, log_ctx, db_ctx
    )
    triage_mode, llm_summary = _try_llm_enrichment(classification, severity, failure_ctx, log_ctx, db_ctx)
    summary = llm_summary or det_summary

    req_ids = failure_ctx.get("request_ids", [])
    error_req_ids = [
        str(e["request_id"])
        for e in log_ctx.get("error_entries", [])
        if e.get("request_id") and str(e["request_id"]) in req_ids
    ]
    primary_req_id = error_req_ids[-1] if error_req_ids else (req_ids[-1] if req_ids else "unavailable")

    return {
        "ticket_title": f"[{severity}] {classification}: {failure_ctx['test_name']}",
        "classification": classification,
        "severity": severity,
        "triage_mode": triage_mode,
        "test": {
            "name": failure_ctx["test_name"],
            "full_title": failure_ctx["full_title"],
            "file": failure_ctx["file"],
            "line": failure_ctx["line"],
            "project": failure_ctx["project"],
        },
        "correlation": {
            "request_ids": req_ids,
            "primary_request_id": primary_req_id,
            "matched_log_count": len(log_ctx.get("matched_entries", [])),
            "error_log_count": len(log_ctx.get("error_entries", [])),
            "detected_chaos_modes": log_ctx.get("detected_chaos_modes", []),
            "sample_log_errors": [
                {
                    "request_id": e.get("request_id"),
                    "level": e.get("level"),
                    "event": e.get("event"),
                    "status_code": e.get("status_code"),
                    "error": e.get("error"),
                }
                for e in log_ctx.get("error_entries", [])[:3]
            ],
        },
        "database_state": {
            "healthy": db_ctx.get("healthy", True),
            "anomalies": db_ctx.get("anomalies", []),
            "inventory_mismatches": db_ctx.get("inventory_mismatches", []),
        },
        "root_cause_summary": summary,
        "recommended_actions": recommendations,
        "error_excerpt": failure_ctx["error_message"][:600],
    }


def run_triage_pipeline(
    results_path: Path,
    log_path: Path,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Run the 4-tool agentic RCA pipeline over all failed tests in a Playwright JSON report."""
    failed_entries = extract_failed_tests(results_path)
    incidents: list[dict[str, Any]] = []

    for entry in failed_entries:
        failure_ctx = inspect_test_failure(entry)
        log_ctx = correlate_server_logs(log_path, failure_ctx["request_ids"])
        db_ctx = inspect_database_state(db_path)
        ticket = classify_and_synthesize(failure_ctx, log_ctx, db_ctx)
        incidents.append(ticket)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "results_source": str(results_path),
        "log_source": str(log_path),
        "total_failures_triaged": len(incidents),
        "triage_mode": incidents[0]["triage_mode"] if incidents else "deterministic_rules",
        "incidents": incidents,
    }


def render_rca_markdown(report: dict[str, Any]) -> str:
    """Format an RCA JSON report as a clean, Jira-ready Markdown document."""
    lines = [
        "# Sentinel Agentic AI QE — Root Cause Analysis Report",
        "",
        f"- **Generated At:** {report.get('generated_at', '')}",
        f"- **Triage Engine Mode:** `{report.get('triage_mode', 'deterministic_rules')}`",
        f"- **Failures Triaged:** {report.get('total_failures_triaged', 0)}",
        "",
    ]

    incidents = report.get("incidents", [])
    if not incidents:
        lines.append("All executed tests passed. No failures to triage.")
        return "\n".join(lines) + "\n"

    for idx, inc in enumerate(incidents, start=1):
        corr = inc["correlation"]
        db = inc["database_state"]
        lines.extend(
            [
                f"## Incident #{idx}: {inc['ticket_title']}",
                "",
                f"- **Classification:** `{inc['classification']}`",
                f"- **Severity:** `{inc['severity']}`",
                f"- **Test:** `{inc['test']['full_title']}` (`{inc['test']['file']}:{inc['test']['line']}`)",
                f"- **Primary `X-Request-ID`:** `{corr['primary_request_id']}`",
                f"- **Detected Chaos Mode:** `{', '.join(corr['detected_chaos_modes']) or 'none'}`",
                f"- **DB Integrity Healthy:** `{db['healthy']}`",
                "",
                "### Root Cause Summary",
                inc["root_cause_summary"],
                "",
                "### Database Consistency Checks",
                *(
                    [f"- {a}" for a in db["anomalies"]]
                    if db["anomalies"]
                    else ["- No SQLite schema or inventory anomalies detected."]
                ),
                "",
                "### Correlated Log Evidence",
                "```json",
                json.dumps(corr["sample_log_errors"], indent=2),
                "```",
                "",
                "### Recommended Remediation",
                *[f"- {action}" for action in inc["recommended_actions"]],
                "",
            ]
        )

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Agentic AI RCA triage on Playwright results.")
    parser.add_argument("--results", type=Path, default=REPO_ROOT / "reports" / "playwright-results.json")
    parser.add_argument("--logs", type=Path, default=REPO_ROOT / "logs" / "app.jsonl")
    parser.add_argument("--db", type=Path, default=REPO_ROOT / "data" / "sentinel.db")
    parser.add_argument("--out-json", type=Path, default=REPO_ROOT / "reports" / "ai_rca_report.json")
    parser.add_argument("--out-md", type=Path, default=REPO_ROOT / "reports" / "ai_rca_report.md")
    args = parser.parse_args()

    report = run_triage_pipeline(args.results, args.logs, args.db)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
    args.out_md.write_text(render_rca_markdown(report), encoding="utf-8")
    print(f"Triaged {report['total_failures_triaged']} failure(s) -> {args.out_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
