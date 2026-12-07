"""AI-Assisted Risk-Based Test Designer (Spec/Gherkin -> Test Plan + Playwright Skeleton)."""

from __future__ import annotations

import argparse
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent


def parse_feature_spec(spec_path: Path) -> dict[str, Any]:
    """Parse feature title and Gherkin scenarios from a .feature or .md specification."""
    text = spec_path.read_text(encoding="utf-8")
    feature_match = re.search(r"^Feature:\s*(.+)$", text, flags=re.MULTILINE)
    feature_name = feature_match.group(1).strip() if feature_match else spec_path.stem

    scenarios: list[dict[str, Any]] = []
    pending_tags: list[str] = []
    current: dict[str, Any] | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("@"):
            pending_tags.extend(t for t in line.split() if t.startswith("@"))
            continue
        if line.startswith("Scenario:"):
            if current is not None:
                scenarios.append(current)
            current = {
                "title": line.split("Scenario:", 1)[1].strip(),
                "tags": pending_tags or ["@regression"],
                "steps": [],
            }
            pending_tags = []
            continue
        if current is not None and any(
            line.startswith(kw) for kw in ("Given ", "When ", "Then ", "And ", "But ")
        ):
            current["steps"].append(line)

    if current is not None:
        scenarios.append(current)

    return {"feature": feature_name, "scenarios": scenarios, "raw_text": text}


def derive_risk_matrix(parsed_spec: dict[str, Any]) -> list[dict[str, str]]:
    """Derive risk-based test dimensions across boundary, auth, concurrency, DB, and chaos."""
    return [
        {
            "risk_area": "Boundary Values & Stock Limits",
            "priority": "P0 - Critical",
            "scenarios": "seats=0 (422), seats=10 (max valid), seats=11 (422), seats > available_seats (409), available_seats=0 (disabled UI + 409 API)",
        },
        {
            "risk_area": "Authentication & JWT Abuse",
            "priority": "P0 - Critical",
            "scenarios": "Missing Bearer header (401), tampered HMAC signature (401), expired exp claim (401), cross-user booking access (404)",
        },
        {
            "risk_area": "Concurrency & Atomic Inventory",
            "priority": "P0 - Critical",
            "scenarios": "20 concurrent VUs booking/cancelling simultaneously without overselling or negative available_seats",
        },
        {
            "risk_area": "SQLite Persistence & Audit Trail",
            "priority": "P1 - High",
            "scenarios": "Every CONFIRMED booking creates BOOKING_CREATED audit_logs row with matching X-Request-ID; cancel restores seats + logs BOOKING_CANCELLED",
        },
        {
            "risk_area": "Fault Resilience & Observability",
            "priority": "P1 - High",
            "scenarios": "checkout_500 & db_inventory_leak chaos toggles caught by automated assertions and correlated via logs/app.jsonl",
        },
    ]


def _optional_llm_notes(parsed_spec: dict[str, Any]) -> tuple[str, str]:
    """Optionally request additional risk edge cases via Gemini/Groq; deterministic fallback."""
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}",
                json={
                    "contents": [
                        {
                            "parts": [
                                {
                                    "text": (
                                        "List 3 concise edge-case QA test ideas for this booking spec:\n"
                                        + parsed_spec["raw_text"][:1500]
                                    )
                                }
                            ]
                        }
                    ]
                },
                timeout=10.0,
            )
            if resp.status_code == 200:
                text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                if text:
                    return "live_llm_gemini", text
        except Exception:
            pass

    return (
        "deterministic_rules",
        "- Verify idempotency / double-cancel rejection (`DELETE /api/bookings/{id}` twice returns `409 Conflict`).\n"
        "- Verify UI displays accessible `role=\"alert\"` error banner on HTTP 500 without losing session state.\n"
        "- Verify WCAG 2.1 AA focus management and contrast across Login, Catalog, Modal, and My Bookings views.",
    )


def generate_test_plan(spec_path: Path) -> str:
    """Generate a risk-based Markdown test plan and Playwright TypeScript skeleton."""
    parsed = parse_feature_spec(spec_path)
    risks = derive_risk_matrix(parsed)
    mode, extra_notes = _optional_llm_notes(parsed)

    lines = [
        f"# AI-Assisted Risk-Based Test Plan — {parsed['feature']}",
        "",
        f"- **Source Spec:** `{spec_path.name}`",
        f"- **Generated At:** {datetime.now(timezone.utc).isoformat()}",
        f"- **Design Engine Mode:** `{mode}`",
        "",
        "## 1. Risk-Based Coverage Matrix",
        "",
        "| Risk Area | Priority | Target Test Cases |",
        "| --- | --- | --- |",
    ]
    for r in risks:
        lines.append(f"| {r['risk_area']} | {r['priority']} | {r['scenarios']} |")

    lines.extend(["", "## 2. Parsed Scenarios & Traceability", ""])
    for idx, sc in enumerate(parsed["scenarios"], start=1):
        tag_str = " ".join(sc["tags"])
        lines.append(f"### {idx}. {sc['title']} ({tag_str})")
        for step in sc["steps"]:
            lines.append(f"- {step}")
        lines.append("")

    lines.extend(
        [
            "## 3. Additional Edge-Case Recommendations",
            "",
            extra_notes,
            "",
            "## 4. Generated Playwright TypeScript Skeleton",
            "",
            "```typescript",
            "import { expect, test } from '../fixtures/testFixtures';",
            "",
            f"test.describe('{parsed['feature']}', () => {{",
        ]
    )

    for sc in parsed["scenarios"]:
        tag_str = " ".join(sc["tags"])
        lines.extend(
            [
                f"  test('{sc['title']} {tag_str}', async ({{ apiClient, dbVerifier }}) => {{",
                "    await apiClient.login('alice', 'SentinelPass123!');",
                "    const integrity = dbVerifier.checkIntegrity();",
                "    expect(integrity.healthy).toBe(true);",
                "  });",
                "",
            ]
        )

    lines.extend(["});", "```", ""])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate risk-based test plan from Gherkin/Markdown spec.")
    parser.add_argument("--spec", type=Path, default=REPO_ROOT / "specs" / "booking_epic.feature")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "reports" / "generated_test_plan.md")
    args = parser.parse_args()

    plan_md = generate_test_plan(args.spec)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(plan_md, encoding="utf-8")
    print(f"Generated risk-based test plan -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
