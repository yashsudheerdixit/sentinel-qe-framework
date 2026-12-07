"""Unit and integration tests for the multi-tool Agentic RCA triage pipeline."""

from __future__ import annotations

import json
from pathlib import Path

from ai_qe.triage_agent import (
    classify_and_synthesize,
    correlate_server_logs,
    inspect_test_failure,
    run_triage_pipeline,
)


def _sample_pw_report(tmp_path: Path, error_message: str, req_id: str, file_name: str = "tests/api/bookings-api.spec.ts") -> Path:
    report = {
        "suites": [
            {
                "title": "Sample Suite",
                "specs": [
                    {
                        "title": "booking check @api",
                        "file": file_name,
                        "line": 42,
                        "tests": [
                            {
                                "projectName": "chromium",
                                "status": "unexpected",
                                "annotations": [{"type": "x-request-id", "description": req_id}],
                                "results": [
                                    {
                                        "status": "failed",
                                        "duration": 150,
                                        "errors": [{"message": error_message}],
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ]
    }
    p = tmp_path / "pw-results.json"
    p.write_text(json.dumps(report), encoding="utf-8")
    return p


def test_triage_classifies_backend_500_with_log_correlation(tmp_path: Path, sut_env: dict[str, Path]) -> None:
    req_id = "req-500deadbeef"
    sut_env["log_path"].write_text(
        json.dumps(
            {
                "timestamp": "2026-12-07T12:00:00Z",
                "level": "ERROR",
                "event": "checkout_failure",
                "request_id": req_id,
                "status_code": 500,
                "chaos_mode": "checkout_500",
                "error": "RuntimeError: ChaosFault[checkout_500]",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    pw_path = _sample_pw_report(tmp_path, "expect(received).toBe(201) Received: 500", req_id)
    report = run_triage_pipeline(pw_path, sut_env["log_path"], sut_env["db_path"])
    assert report["total_failures_triaged"] == 1
    inc = report["incidents"][0]
    assert inc["classification"] == "BACKEND_500_REGRESSION"
    assert inc["correlation"]["primary_request_id"] == req_id
    assert inc["correlation"]["matched_log_count"] == 1


def test_triage_classifies_all_remaining_categories(tmp_path: Path) -> None:
    log_path = tmp_path / "empty.jsonl"
    log_path.write_text("", encoding="utf-8")

    # 1. DB_INTEGRITY_BUG
    db_ticket = classify_and_synthesize(
        inspect_test_failure(
            json.loads(_sample_pw_report(tmp_path, "Expected available_seats to be 16", "req-db111").read_text())["suites"][0]["specs"][0]["tests"][0]
            | {"title": "db leak", "full_title": "db leak", "file": "api.ts", "line": 10}
        ),
        correlate_server_logs(log_path, ["req-db111"]),
        {"healthy": False, "anomalies": ["Inventory seat count mismatch"], "inventory_mismatches": [{"id": 1}]},
    )
    assert db_ticket["classification"] == "DB_INTEGRITY_BUG"

    # 2. AUTH_FAILURE
    auth_ticket = classify_and_synthesize(
        {
            "test_name": "auth test",
            "full_title": "auth test",
            "project": "chromium",
            "file": "api.ts",
            "line": 20,
            "error_message": "Expected 200, received 401 Unauthorized",
            "request_ids": ["req-auth1"],
        },
        {"matched_entries": [], "error_entries": [], "detected_chaos_modes": []},
        {"healthy": True, "anomalies": []},
    )
    assert auth_ticket["classification"] == "AUTH_FAILURE"

    # 3. FLAKY_LOCATOR
    loc_ticket = classify_and_synthesize(
        {
            "test_name": "ui test",
            "full_title": "ui test",
            "project": "chromium",
            "file": "e2e.ts",
            "line": 30,
            "error_message": "TimeoutError: locator.click: Timeout 10000ms exceeded waiting for getByTestId('book-btn-1')",
            "request_ids": [],
        },
        {"matched_entries": [], "error_entries": [], "detected_chaos_modes": []},
        {"healthy": True, "anomalies": []},
    )
    assert loc_ticket["classification"] == "FLAKY_LOCATOR"

    # 4. API_CONTRACT_MISMATCH
    contract_ticket = classify_and_synthesize(
        {
            "test_name": "schema test",
            "full_title": "schema test",
            "project": "chromium",
            "file": "api.ts",
            "line": 40,
            "error_message": "ZodError: Required field 'booking_ref' missing in response payload",
            "request_ids": ["req-zod1"],
        },
        {"matched_entries": [], "error_entries": [], "detected_chaos_modes": []},
        {"healthy": True, "anomalies": []},
    )
    assert contract_ticket["classification"] == "API_CONTRACT_MISMATCH"
