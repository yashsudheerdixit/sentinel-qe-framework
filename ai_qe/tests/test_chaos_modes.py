"""Pytest verification of controlled fault-injection modes and log correlation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sut.db_query import run_db_integrity_checks


def _login_headers(client: TestClient) -> dict[str, str]:
    token = client.post("/api/auth/login", json={"username": "alice", "password": "SentinelPass123!"}).json()[
        "access_token"
    ]
    return {"Authorization": f"Bearer {token}"}


def test_chaos_checkout_500_header_emits_correlated_error_log(
    client: TestClient, sut_env: dict[str, Path]
) -> None:
    headers = {**_login_headers(client), "X-Chaos-Mode": "checkout_500", "X-Request-ID": "req-chaos500a1"}
    resp = client.post(
        "/api/bookings",
        headers=headers,
        json={"item_id": 1, "seats": 1, "passenger_name": "Chaos 500 User"},
    )
    assert resp.status_code == 500
    assert resp.headers["X-Request-ID"] == "req-chaos500a1"

    log_lines = [json.loads(line) for line in sut_env["log_path"].read_text(encoding="utf-8").splitlines() if line]
    matched = [entry for entry in log_lines if entry.get("request_id") == "req-chaos500a1"]
    assert any(entry.get("level") == "ERROR" and "checkout_500" in str(entry.get("error", "")) for entry in matched)


def test_chaos_db_inventory_leak_env_causes_detectable_db_anomaly(
    client: TestClient, sut_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHAOS_MODE", "db_inventory_leak")
    headers = _login_headers(client)
    before = client.get("/api/items/2").json()["available_seats"]

    resp = client.post(
        "/api/bookings",
        headers=headers,
        json={"item_id": 2, "seats": 2, "passenger_name": "Leak Tester"},
    )
    assert resp.status_code == 201

    after = client.get("/api/items/2").json()["available_seats"]
    assert after == before  # Seat count leaked (did not decrement)

    integrity = run_db_integrity_checks(sut_env["db_path"])
    assert integrity["healthy"] is False
    assert len(integrity["inventory_mismatches"]) == 1
