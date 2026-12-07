"""Aggregate Playwright, Pytest, Performance, and Chaos RCA metrics into docs/data/qe_metrics.json."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent


def _collect_playwright_specs(suite: dict[str, Any], collected: list[dict[str, Any]]) -> None:
    for spec in suite.get("specs", []):
        title = str(spec.get("title", ""))
        tags = [t for t in ("@e2e", "@api", "@db", "@a11y", "@negative", "@smoke", "@regression") if t in title]
        for t_entry in spec.get("tests", []):
            results = t_entry.get("results", [])
            latest = results[-1] if results else {}
            status = latest.get("status", "unknown")
            duration_ms = float(latest.get("duration", 0.0))
            collected.append(
                {
                    "title": title,
                    "file": spec.get("file", ""),
                    "project": t_entry.get("projectName", "chromium"),
                    "tags": tags,
                    "status": status,
                    "duration_ms": duration_ms,
                }
            )
    for child in suite.get("suites", []):
        _collect_playwright_specs(child, collected)


def summarize_playwright(pw_path: Path) -> dict[str, Any]:
    """Summarize Playwright JSON report by overall status, layer tag, and browser project."""
    if not pw_path.exists():
        return {
            "total": 0,
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "pass_rate_pct": 0.0,
            "duration_ms": 0.0,
            "by_layer": {},
            "by_project": {},
        }

    data = json.loads(pw_path.read_text(encoding="utf-8"))
    entries: list[dict[str, Any]] = []
    for suite in data.get("suites", []):
        _collect_playwright_specs(suite, entries)

    total = len(entries)
    passed = sum(1 for e in entries if e["status"] == "passed")
    skipped = sum(1 for e in entries if e["status"] == "skipped")
    failed = total - passed - skipped
    pass_rate = round((passed / total) * 100.0, 1) if total else 0.0
    total_duration_ms = round(sum(e["duration_ms"] for e in entries), 1)

    layer_stats: dict[str, dict[str, Any]] = {}
    for layer_tag in ("@e2e", "@api", "@db", "@a11y", "@negative"):
        layer_key = layer_tag.lstrip("@")
        matching = [e for e in entries if layer_tag in e["tags"]]
        l_passed = sum(1 for e in matching if e["status"] == "passed")
        l_total = len(matching)
        layer_stats[layer_key] = {
            "total": l_total,
            "passed": l_passed,
            "failed": l_total - l_passed,
            "avg_duration_ms": round(sum(e["duration_ms"] for e in matching) / l_total, 1) if l_total else 0.0,
        }

    proj_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in entries:
        proj_groups[e["project"]].append(e)
    by_project = {
        proj: {
            "total": len(items),
            "passed": sum(1 for i in items if i["status"] == "passed"),
            "failed": sum(1 for i in items if i["status"] != "passed"),
        }
        for proj, items in sorted(proj_groups.items())
    }

    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "pass_rate_pct": pass_rate,
        "duration_ms": total_duration_ms,
        "by_layer": layer_stats,
        "by_project": by_project,
    }


def export_metrics(
    pw_path: Path,
    perf_path: Path,
    chaos_path: Path,
    pytest_path: Path,
    out_path: Path,
) -> dict[str, Any]:
    """Build combined QE metrics JSON for the static observability dashboard."""
    pw_summary = summarize_playwright(pw_path)
    perf_summary = json.loads(perf_path.read_text(encoding="utf-8")) if perf_path.exists() else {}
    chaos_summary = json.loads(chaos_path.read_text(encoding="utf-8")) if chaos_path.exists() else {}
    pytest_summary = json.loads(pytest_path.read_text(encoding="utf-8")) if pytest_path.exists() else {}

    py_total = int(pytest_summary.get("total", 0))
    py_passed = int(pytest_summary.get("passed", 0))
    total_checks = pw_summary["total"] + py_total
    total_passed = pw_summary["passed"] + py_passed
    combined_pass_rate = round((total_passed / total_checks) * 100.0, 1) if total_checks else 0.0

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overview": {
            "total_automated_checks": total_checks,
            "total_passed": total_passed,
            "overall_pass_rate_pct": combined_pass_rate,
            "p95_latency_ms": perf_summary.get("latency_ms", {}).get("p95", 0.0),
            "perf_sla_passed": perf_summary.get("sla", {}).get("passed", False),
            "chaos_defects_diagnosed": chaos_summary.get("scenarios_verified", 0),
        },
        "playwright": pw_summary,
        "pytest": pytest_summary,
        "performance": perf_summary,
        "chaos_rca": chaos_summary,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Export Sentinel QE metrics to docs/data/qe_metrics.json.")
    parser.add_argument("--playwright", type=Path, default=REPO_ROOT / "reports" / "playwright-results.json")
    parser.add_argument("--perf", type=Path, default=REPO_ROOT / "reports" / "perf_summary.json")
    parser.add_argument("--chaos", type=Path, default=REPO_ROOT / "reports" / "chaos_rca_demo.json")
    parser.add_argument("--pytest", type=Path, default=REPO_ROOT / "reports" / "pytest_summary.json")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "docs" / "data" / "qe_metrics.json")
    args = parser.parse_args()

    payload = export_metrics(args.playwright, args.perf, args.chaos, args.pytest, args.output)
    print(
        f"Exported QE metrics -> {args.output} "
        f"(checks={payload['overview']['total_automated_checks']}, "
        f"pass_rate={payload['overview']['overall_pass_rate_pct']}%)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
