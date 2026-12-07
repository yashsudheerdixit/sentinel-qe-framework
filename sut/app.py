"""Sentinel Booking & Reservations Platform (FastAPI SUT)."""

from __future__ import annotations

import os
import secrets
import time
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from sut.auth import JWT_EXPIRES_SECONDS, create_access_token, get_current_user
from sut.db import DB_WRITE_LOCK, get_connection, init_db, utc_now_iso, verify_password
from sut.logging_config import write_log_event

STATIC_DIR = Path(__file__).resolve().parent / "static"
VALID_CHAOS_MODES = {"none", "db_inventory_leak", "checkout_500"}


class LoginRequest(BaseModel):
    """Credentials payload for user authentication."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class CreateBookingRequest(BaseModel):
    """Validated payload for creating a reservation."""

    item_id: int = Field(gt=0)
    seats: int = Field(gt=0, le=10)
    passenger_name: str = Field(min_length=2, max_length=100)


def resolve_chaos_mode(request: Request) -> Literal["none", "db_inventory_leak", "checkout_500"]:
    """Resolve active chaos mode from X-Chaos-Mode header or CHAOS_MODE env var."""
    header_mode = request.headers.get("X-Chaos-Mode")
    raw_mode = (header_mode if header_mode is not None else os.environ.get("CHAOS_MODE", "none")).strip().lower()
    if raw_mode in VALID_CHAOS_MODES:
        return raw_mode  # type: ignore[return-value]
    return "none"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and baseline seed data on application startup."""
    init_db()
    yield


app = FastAPI(
    title="Sentinel Booking & Reservations SUT",
    version="1.0.0",
    description="Deterministic Booking & Inventory System Under Test for Sentinel QE Framework.",
    lifespan=lifespan,
)


@app.middleware("http")
async def request_correlation_middleware(request: Request, call_next: Any) -> Response:
    """Attach X-Request-ID, track timing, and emit structured JSONL logs."""
    incoming_req_id = request.headers.get("X-Request-ID")
    request_id = incoming_req_id.strip() if incoming_req_id and incoming_req_id.strip() else f"req-{secrets.token_hex(6)}"
    request.state.request_id = request_id
    request.state.user_id = None
    chaos_mode = resolve_chaos_mode(request)
    request.state.chaos_mode = chaos_mode
    start = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception as exc:
        duration_ms = (time.perf_counter() - start) * 1000.0
        tb_text = traceback.format_exc()
        write_log_event(
            level="ERROR",
            event="http_unhandled_exception",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status_code=500,
            duration_ms=duration_ms,
            chaos_mode=chaos_mode,
            user_id=getattr(request.state, "user_id", None),
            error=f"{type(exc).__name__}: {exc}",
            traceback_text=tb_text,
        )
        error_response = JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error during reservation processing", "request_id": request_id},
        )
        error_response.headers["X-Request-ID"] = request_id
        return error_response

    duration_ms = (time.perf_counter() - start) * 1000.0
    response.headers["X-Request-ID"] = request_id
    level = "INFO" if response.status_code < 400 else ("WARNING" if response.status_code < 500 else "ERROR")
    write_log_event(
        level=level,
        event="http_request",
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        duration_ms=duration_ms,
        chaos_mode=chaos_mode,
        user_id=getattr(request.state, "user_id", None),
    )
    return response


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    """Serve the clean, accessible Booking & Reservations web UI."""
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/health")
def health_check(request: Request) -> dict[str, Any]:
    """Liveness and database connectivity check."""
    conn = get_connection()
    try:
        conn.execute("SELECT 1").fetchone()
    finally:
        conn.close()
    return {
        "status": "ok",
        "service": "sentinel-sut",
        "chaos_mode": request.state.chaos_mode,
        "db_ok": True,
        "request_id": request.state.request_id,
    }


@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request) -> dict[str, Any]:
    """Authenticate user credentials and issue a signed JWT access token."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, username, email, password_hash, full_name, role FROM users WHERE username = ? OR email = ?",
            (payload.username.strip(), payload.username.strip()),
        ).fetchone()
    finally:
        conn.close()

    if row is None or not verify_password(payload.password, row["password_hash"]):
        write_log_event(
            level="WARNING",
            event="auth_login_failed",
            request_id=request.state.request_id,
            method=request.method,
            path=request.url.path,
            status_code=401,
            chaos_mode=request.state.chaos_mode,
            error=f"Invalid credentials for user '{payload.username}'",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    request.state.user_id = int(row["id"])
    token = create_access_token(user_id=int(row["id"]), username=row["username"], role=row["role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": JWT_EXPIRES_SECONDS,
        "user": {
            "id": int(row["id"]),
            "username": row["username"],
            "email": row["email"],
            "full_name": row["full_name"],
            "role": row["role"],
        },
    }


@app.get("/api/auth/me")
def get_me(request: Request, current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Return authenticated user profile."""
    request.state.user_id = current_user["user_id"]
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, username, email, full_name, role FROM users WHERE id = ?",
            (current_user["user_id"],),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return dict(row)


@app.get("/api/items")
def list_items(
    q: str | None = Query(default=None, description="Search query across title, SKU, origin, destination"),
    category: str | None = Query(default=None, description="Filter by category (FLIGHT, RAIL, PACKAGE, LOUNGE)"),
    available_only: bool = Query(default=False, description="Only return items with available_seats > 0"),
) -> dict[str, Any]:
    """Search and filter travel inventory items."""
    clauses: list[str] = []
    params: list[Any] = []

    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(title LIKE ? OR sku LIKE ? OR origin LIKE ? OR destination LIKE ? OR description LIKE ?)")
        params.extend([like, like, like, like, like])

    if category and category.strip() and category.strip().upper() != "ALL":
        clauses.append("UPPER(category) = UPPER(?)")
        params.append(category.strip())

    if available_only:
        clauses.append("available_seats > 0")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT id, sku, title, category, origin, destination, price_cents,
               available_seats, total_seats, description, updated_at
        FROM inventory_items
        {where_sql}
        ORDER BY id ASC
    """
    conn = get_connection()
    try:
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()
    return {"items": [dict(r) for r in rows], "total": len(rows)}


@app.get("/api/items/{item_id}")
def get_item(item_id: int) -> dict[str, Any]:
    """Fetch a single inventory item by ID."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT id, sku, title, category, origin, destination, price_cents,
                   available_seats, total_seats, description, updated_at
            FROM inventory_items WHERE id = ?
            """,
            (item_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory item not found")
    return dict(row)


@app.post("/api/bookings", status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: CreateBookingRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Validate seat stock, decrement inventory atomically, and record booking + audit log."""
    request.state.user_id = current_user["user_id"]
    chaos_mode = request.state.chaos_mode

    if chaos_mode == "checkout_500":
        try:
            raise RuntimeError(
                "ChaosFault[checkout_500]: Downstream reservation settlement service timed out during commit"
            )
        except RuntimeError as exc:
            write_log_event(
                level="ERROR",
                event="checkout_failure",
                request_id=request.state.request_id,
                method=request.method,
                path=request.url.path,
                status_code=500,
                chaos_mode=chaos_mode,
                user_id=current_user["user_id"],
                error=f"{type(exc).__name__}: {exc}",
                traceback_text=traceback.format_exc(),
                extra={"item_id": payload.item_id, "seats": payload.seats},
            )
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "detail": "Checkout settlement service unavailable (500)",
                    "request_id": request.state.request_id,
                },
            )

    conn = get_connection()
    now = utc_now_iso()
    try:
        with DB_WRITE_LOCK:
            conn.execute("BEGIN IMMEDIATE;")
            item = conn.execute(
                "SELECT id, sku, title, price_cents, available_seats FROM inventory_items WHERE id = ?",
                (payload.item_id,),
            ).fetchone()
            if item is None:
                conn.rollback()
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory item not found")

            if int(item["available_seats"]) < payload.seats:
                conn.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Insufficient seats available for '{item['title']}' (requested {payload.seats}, available {item['available_seats']})",
                )

            if chaos_mode == "db_inventory_leak":
                # Intentional fault injection: inserts CONFIRMED booking without decrementing available_seats
                write_log_event(
                    level="WARNING",
                    event="chaos_inventory_leak_injected",
                    request_id=request.state.request_id,
                    method=request.method,
                    path=request.url.path,
                    chaos_mode=chaos_mode,
                    user_id=current_user["user_id"],
                    error="ChaosFault[db_inventory_leak]: Skipped atomic available_seats decrement",
                    extra={"item_id": payload.item_id, "seats": payload.seats},
                )
            else:
                conn.execute(
                    "UPDATE inventory_items SET available_seats = available_seats - ?, updated_at = ? WHERE id = ?",
                    (payload.seats, now, payload.item_id),
                )

            booking_ref = f"SNT-{secrets.token_hex(3).upper()}"
            total_price_cents = int(item["price_cents"]) * payload.seats
            cursor = conn.execute(
                """
                INSERT INTO bookings
                (booking_ref, user_id, item_id, seats, total_price_cents, status, passenger_name, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'CONFIRMED', ?, ?, ?)
                """,
                (
                    booking_ref,
                    current_user["user_id"],
                    payload.item_id,
                    payload.seats,
                    total_price_cents,
                    payload.passenger_name.strip(),
                    now,
                    now,
                ),
            )
            booking_id = int(cursor.lastrowid)

            conn.execute(
                """
                INSERT INTO audit_logs
                (entity_type, entity_id, action, actor_user_id, request_id, details, created_at)
                VALUES ('booking', ?, 'BOOKING_CREATED', ?, ?, ?, ?)
                """,
                (
                    booking_id,
                    current_user["user_id"],
                    request.state.request_id,
                    f"item_id={payload.item_id};seats={payload.seats};chaos_mode={chaos_mode}",
                    now,
                ),
            )
            conn.commit()

            booking_row = conn.execute(
                """
                SELECT b.id, b.booking_ref, b.user_id, b.item_id, i.sku AS item_sku, i.title AS item_title,
                       i.category AS item_category, b.seats, b.total_price_cents, b.status,
                       b.passenger_name, b.created_at, b.updated_at
                FROM bookings b
                JOIN inventory_items i ON i.id = b.item_id
                WHERE b.id = ?
                """,
                (booking_id,),
            ).fetchone()
            return dict(booking_row)
    except HTTPException:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/api/bookings")
def list_bookings(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """List bookings owned by the authenticated user."""
    request.state.user_id = current_user["user_id"]
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT b.id, b.booking_ref, b.user_id, b.item_id, i.sku AS item_sku, i.title AS item_title,
                   i.category AS item_category, b.seats, b.total_price_cents, b.status,
                   b.passenger_name, b.created_at, b.updated_at
            FROM bookings b
            JOIN inventory_items i ON i.id = b.item_id
            WHERE b.user_id = ?
            ORDER BY b.id DESC
            """,
            (current_user["user_id"],),
        ).fetchall()
    finally:
        conn.close()
    return {"bookings": [dict(r) for r in rows], "total": len(rows)}


@app.get("/api/bookings/{booking_id}")
def get_booking(
    booking_id: int,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Fetch a specific booking owned by the authenticated user (or any if admin)."""
    request.state.user_id = current_user["user_id"]
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT b.id, b.booking_ref, b.user_id, b.item_id, i.sku AS item_sku, i.title AS item_title,
                   i.category AS item_category, b.seats, b.total_price_cents, b.status,
                   b.passenger_name, b.created_at, b.updated_at
            FROM bookings b
            JOIN inventory_items i ON i.id = b.item_id
            WHERE b.id = ?
            """,
            (booking_id,),
        ).fetchone()
    finally:
        conn.close()

    if row is None or (int(row["user_id"]) != current_user["user_id"] and current_user["role"] != "admin"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    return dict(row)


@app.delete("/api/bookings/{booking_id}")
def cancel_booking(
    booking_id: int,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Cancel a CONFIRMED booking, restore inventory seats atomically, and log audit event."""
    request.state.user_id = current_user["user_id"]
    conn = get_connection()
    now = utc_now_iso()
    try:
        with DB_WRITE_LOCK:
            conn.execute("BEGIN IMMEDIATE;")
            booking = conn.execute(
                "SELECT id, user_id, item_id, seats, status FROM bookings WHERE id = ?",
                (booking_id,),
            ).fetchone()
            if booking is None or (int(booking["user_id"]) != current_user["user_id"] and current_user["role"] != "admin"):
                conn.rollback()
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

            if booking["status"] == "CANCELLED":
                conn.rollback()
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking is already cancelled")

            conn.execute(
                "UPDATE bookings SET status = 'CANCELLED', updated_at = ? WHERE id = ?",
                (now, booking_id),
            )
            conn.execute(
                "UPDATE inventory_items SET available_seats = available_seats + ?, updated_at = ? WHERE id = ?",
                (int(booking["seats"]), now, int(booking["item_id"])),
            )
            conn.execute(
                """
                INSERT INTO audit_logs
                (entity_type, entity_id, action, actor_user_id, request_id, details, created_at)
                VALUES ('booking', ?, 'BOOKING_CANCELLED', ?, ?, ?, ?)
                """,
                (
                    booking_id,
                    current_user["user_id"],
                    request.state.request_id,
                    f"item_id={booking['item_id']};restored_seats={booking['seats']}",
                    now,
                ),
            )
            conn.commit()

            updated = conn.execute(
                """
                SELECT b.id, b.booking_ref, b.user_id, b.item_id, i.sku AS item_sku, i.title AS item_title,
                       i.category AS item_category, b.seats, b.total_price_cents, b.status,
                       b.passenger_name, b.created_at, b.updated_at
                FROM bookings b
                JOIN inventory_items i ON i.id = b.item_id
                WHERE b.id = ?
                """,
                (booking_id,),
            ).fetchone()
            return dict(updated)
    except HTTPException:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
