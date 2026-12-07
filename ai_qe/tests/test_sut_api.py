"""Pytest suite verifying SUT REST API, JWT auth, and atomic SQLite transactions."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from sut.auth import create_access_token
from sut.db import get_connection
from sut.db_query import run_db_integrity_checks


def _auth_headers(client: TestClient, username: str = "alice") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": username, "password": "SentinelPass123!"})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_request_id_header(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.headers.get("X-Request-ID", "").startswith("req-")
    body = resp.json()
    assert body["status"] == "ok"
    assert body["db_ok"] is True


def test_jwt_auth_rejects_missing_tampered_and_expired(client: TestClient) -> None:
    assert client.get("/api/bookings").status_code == 401
    assert client.get("/api/bookings", headers={"Authorization": "Bearer invalid.jwt.sig"}).status_code == 401

    expired = create_access_token(user_id=1, username="alice", role="customer", expires_delta=timedelta(seconds=-60))
    assert client.get("/api/bookings", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_items_search_and_category_filter(client: TestClient) -> None:
    resp = client.get("/api/items", params={"category": "RAIL", "q": "TGV"})
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["sku"] == "RAIL-PAR-NCE-401"


def test_booking_lifecycle_updates_db_and_audit_logs(client: TestClient, sut_env: dict[str, Path]) -> None:
    headers = _auth_headers(client)
    before_item = client.get("/api/items/1").json()
    initial_seats = before_item["available_seats"]

    create_resp = client.post(
        "/api/bookings",
        headers=headers,
        json={"item_id": 1, "seats": 3, "passenger_name": "Pytest Traveler"},
    )
    assert create_resp.status_code == 201
    booking = create_resp.json()
    req_id = create_resp.headers["X-Request-ID"]

    after_item = client.get("/api/items/1").json()
    assert after_item["available_seats"] == initial_seats - 3

    conn = get_connection(sut_env["db_path"])
    try:
        audits = conn.execute(
            "SELECT action, request_id FROM audit_logs WHERE entity_type = 'booking' AND entity_id = ?",
            (booking["id"],),
        ).fetchall()
        assert [(a["action"], a["request_id"]) for a in audits] == [("BOOKING_CREATED", req_id)]
    finally:
        conn.close()

    cancel_resp = client.delete(f"/api/bookings/{booking['id']}", headers=headers)
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "CANCELLED"

    # Double cancel must return 409
    assert client.delete(f"/api/bookings/{booking['id']}", headers=headers).status_code == 409

    restored_item = client.get("/api/items/1").json()
    assert restored_item["available_seats"] == initial_seats
    assert run_db_integrity_checks(sut_env["db_path"])["healthy"] is True


def test_booking_out_of_stock_and_validation_errors(client: TestClient) -> None:
    headers = _auth_headers(client)
    # Item 10 has 0 seats
    assert (
        client.post(
            "/api/bookings",
            headers=headers,
            json={"item_id": 10, "seats": 1, "passenger_name": "Sold Out Test"},
        ).status_code
        == 409
    )
    # Invalid seats
    assert (
        client.post(
            "/api/bookings",
            headers=headers,
            json={"item_id": 1, "seats": 0, "passenger_name": "Invalid Seats"},
        ).status_code
        == 422
    )
