"""Tests for AI-Assisted Risk-Based Test Designer (spec_to_tests.py)."""

from __future__ import annotations

from pathlib import Path

from ai_qe.spec_to_tests import generate_test_plan, parse_feature_spec

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_parse_feature_spec_and_generate_plan() -> None:
    spec_path = REPO_ROOT / "specs" / "booking_epic.feature"
    parsed = parse_feature_spec(spec_path)
    assert "Travel Inventory Search" in parsed["feature"]
    assert len(parsed["scenarios"]) >= 4

    plan_md = generate_test_plan(spec_path)
    assert "Risk-Based Coverage Matrix" in plan_md
    assert "Generated Playwright TypeScript Skeleton" in plan_md
    assert "Boundary Values & Stock Limits" in plan_md
