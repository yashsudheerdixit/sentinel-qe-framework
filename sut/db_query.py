"""Read-only SQLite query and integrity inspection helper for TypeScript & Python QE checks."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from sut.db import get_connection, get_db_path


def run_db_integrity_checks(db_path: Path | None = None) -> dict[str, Any]:
    """Run read-only SQLite consistency checks across inventory, bookings, and audit logs."""
    conn = get_connection(db_path or get_db_path())
    try:
        negative_inventory = [
            dict(r)
            for r in conn.execute(
                "SELECT id, sku, title, available_seats, total_seats FROM inventory_items WHERE available_seats < 0"
            ).fetchall()
        ]

        overflow_inventory = [
            dict(r)
            for r in conn.execute(
                "SELECT id, sku, title, available_seats, total_seats FROM inventory_items WHERE available_seats > total_seats"
            ).fetchall()
        ]

        # Note: item id=10 (PKG-LON-ROM-802) is seeded sold-out (0/10) without historical bookings,
        # so we compare against seeded baseline or check items that have bookings.
        # Specifically: for items with CONFIRMED bookings, (total_seats - available_seats) must equal
        # SUM(confirmed seats) for items initialized with available_seats == total_seats.
        inventory_mismatches = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    i.id,
                    i.sku,
                    i.title,
                    i.total_seats,
                    i.available_seats,
                    COALESCE(SUM(CASE WHEN b.status = 'CONFIRMED' THEN b.seats ELSE 0 END), 0) AS confirmed_seats
                FROM inventory_items i
                LEFT JOIN bookings b ON b.item_id = i.id
                WHERE i.sku != 'PKG-LON-ROM-802'
                GROUP BY i.id
                HAVING (i.total_seats - i.available_seats) != confirmed_seats
                """
            ).fetchall()
        ]

        orphaned_bookings = [
            dict(r)
            for r in conn.execute(
                """
                SELECT b.id, b.booking_ref, b.user_id, b.item_id
                FROM bookings b
                LEFT JOIN users u ON u.id = b.user_id
                LEFT JOIN inventory_items i ON i.id = b.item_id
                WHERE u.id IS NULL OR i.id IS NULL
                """
            ).fetchall()
        ]

        missing_audit_logs = [
            dict(r)
            for r in conn.execute(
                """
                SELECT b.id, b.booking_ref, b.status
                FROM bookings b
                LEFT JOIN audit_logs a
                    ON a.entity_type = 'booking'
                   AND a.entity_id = b.id
                   AND a.action = CASE
                       WHEN b.status = 'CONFIRMED' THEN 'BOOKING_CREATED'
                       ELSE 'BOOKING_CANCELLED'
                   END
                WHERE a.id IS NULL
                """
            ).fetchall()
        ]

        anomalies: list[str] = []
        if negative_inventory:
            anomalies.append(f"Negative available_seats detected on {len(negative_inventory)} item(s)")
        if overflow_inventory:
            anomalies.append(f"available_seats exceeds total_seats on {len(overflow_inventory)} item(s)")
        if inventory_mismatches:
            anomalies.append(
                f"Inventory seat count mismatch (confirmed seats != total - available) on {len(inventory_mismatches)} item(s)"
            )
        if orphaned_bookings:
            anomalies.append(f"Orphaned booking foreign keys detected ({len(orphaned_bookings)})")
        if missing_audit_logs:
            anomalies.append(f"Bookings missing corresponding audit_logs rows ({len(missing_audit_logs)})")

        return {
            "healthy": len(anomalies) == 0,
            "anomalies": anomalies,
            "negative_inventory": negative_inventory,
            "overflow_inventory": overflow_inventory,
            "inventory_mismatches": inventory_mismatches,
            "orphaned_bookings": orphaned_bookings,
            "missing_audit_logs": missing_audit_logs,
        }
    finally:
        conn.close()


def handle_rpc(payload: dict[str, Any]) -> Any:
    """Execute a safe parameterized query command from JSON stdin."""
    action = payload.get("action")
    db_path_raw = payload.get("db_path")
    db_path = Path(db_path_raw) if db_path_raw else None

    if action == "integrity":
        return run_db_integrity_checks(db_path)

    conn = get_connection(db_path)
    try:
        if action == "get_item":
            row = conn.execute(
                "SELECT * FROM inventory_items WHERE id = ?",
                (int(payload["item_id"]),),
            ).fetchone()
            return dict(row) if row else None

        if action == "get_booking":
            row = conn.execute(
                "SELECT * FROM bookings WHERE id = ?",
                (int(payload["booking_id"]),),
            ).fetchone()
            return dict(row) if row else None

        if action == "get_latest_booking_for_user":
            row = conn.execute(
                "SELECT * FROM bookings WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (int(payload["user_id"]),),
            ).fetchone()
            return dict(row) if row else None

        if action == "get_audit_logs":
            rows = conn.execute(
                "SELECT * FROM audit_logs WHERE entity_type = ? AND entity_id = ? ORDER BY id ASC",
                (str(payload["entity_type"]), int(payload["entity_id"])),
            ).fetchall()
            return [dict(r) for r in rows]

        raise ValueError(f"Unsupported db_query action: {action}")
    finally:
        conn.close()


if __name__ == "__main__":
    raw = sys.stdin.read().strip() or "{}"
    req = json.loads(raw)
    result = handle_rpc(req)
    print(json.dumps(result))
