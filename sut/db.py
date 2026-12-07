"""SQLite database schema, deterministic seeding, and connection helpers for the SUT."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "sentinel.db"
DB_WRITE_LOCK = threading.RLock()


def get_db_path() -> Path:
    """Resolve the active SQLite database path from environment or default."""
    env_path = os.environ.get("SENTINEL_DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


PBKDF2_ITERATIONS = 10_000


def hash_password(password: str, salt: str | None = None, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random or supplied salt."""
    actual_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        actual_salt.encode("utf-8"),
        iterations,
    ).hex()
    return f"pbkdf2_sha256${iterations}${actual_salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    parts = stored_hash.split("$")
    if len(parts) == 4 and parts[0] == "pbkdf2_sha256":
        iterations = int(parts[1])
        salt, expected_digest = parts[2], parts[3]
        candidate = hash_password(password, salt=salt, iterations=iterations)
        return hmac.compare_digest(candidate, stored_hash)
    if len(parts) == 2:
        salt, expected_digest = parts
        candidate = hash_password(password, salt=salt, iterations=100_000)
        return hmac.compare_digest(candidate.split("$")[-1], expected_digest)
    return False


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys, busy timeout, and WAL-safe sync."""
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'customer',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inventory_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
    available_seats INTEGER NOT NULL,
    total_seats INTEGER NOT NULL CHECK(total_seats >= 0),
    description TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_ref TEXT UNIQUE NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id),
    item_id INTEGER NOT NULL REFERENCES inventory_items(id),
    seats INTEGER NOT NULL CHECK(seats > 0),
    total_price_cents INTEGER NOT NULL CHECK(total_price_cents >= 0),
    status TEXT NOT NULL CHECK(status IN ('CONFIRMED', 'CANCELLED')),
    passenger_name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    actor_user_id INTEGER REFERENCES users(id),
    request_id TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

SEED_USERS = [
    ("alice", "alice@sentinel-travel.dev", "SentinelPass123!", "Alice Mercer", "customer"),
    ("bob", "bob@sentinel-travel.dev", "SentinelPass123!", "Bob Vance", "customer"),
    ("admin", "admin@sentinel-travel.dev", "AdminPass123!", "Sentinel Admin", "admin"),
]

SEED_ITEMS = [
    (
        "FLT-BLR-FRA-101",
        "Bengaluru to Frankfurt Nonstop",
        "FLIGHT",
        "BLR",
        "FRA",
        68500,
        24,
        24,
        "Direct overnight widebody flight with checked baggage and meal service.",
    ),
    (
        "FLT-BLR-NCE-204",
        "Bengaluru to Nice Cote d'Azur",
        "FLIGHT",
        "BLR",
        "NCE",
        74200,
        18,
        18,
        "One-stop European business & leisure fare to the French Riviera.",
    ),
    (
        "FLT-DEL-LHR-309",
        "Delhi to London Heathrow Express",
        "FLIGHT",
        "DEL",
        "LHR",
        62000,
        30,
        30,
        "Morning departure with priority boarding and flexible change window.",
    ),
    (
        "RAIL-PAR-NCE-401",
        "Paris Gare de Lyon to Nice TGV",
        "RAIL",
        "PAR",
        "NCE",
        18900,
        40,
        40,
        "High-speed TGV inOui first-class coach along the Mediterranean coast.",
    ),
    (
        "RAIL-ZRH-MUC-412",
        "Zurich HB to Munich EuroCity",
        "RAIL",
        "ZRH",
        "MUC",
        11500,
        32,
        32,
        "Scenic cross-border rail corridor with panoramic seating and Wi-Fi.",
    ),
    (
        "PKG-MAD-BCN-501",
        "Madrid + Barcelona Weekend Pass",
        "PACKAGE",
        "MAD",
        "BCN",
        45900,
        12,
        12,
        "Round-trip AVE rail plus two-night boutique hotel stay near Passeig de Gracia.",
    ),
    (
        "PKG-BOM-DXB-515",
        "Mumbai to Dubai Executive Bundle",
        "PACKAGE",
        "BOM",
        "DXB",
        53000,
        15,
        15,
        "Return airfare, airport chauffeur transfer, and 3-night marina stay.",
    ),
    (
        "LNG-FRA-SEN-601",
        "Frankfurt Terminal 1 Senator Lounge",
        "LOUNGE",
        "FRA",
        "FRA",
        6500,
        20,
        20,
        "Three-hour quiet workspace, hot buffet, shower suites, and fast-track Wi-Fi.",
    ),
    (
        "FLT-SIN-SYD-707",
        "Singapore to Sydney Limited Fare",
        "FLIGHT",
        "SIN",
        "SYD",
        59000,
        2,
        2,
        "Last-minute promotional inventory with only two seats remaining.",
    ),
    (
        "PKG-LON-ROM-802",
        "London to Rome Sold-Out Special",
        "PACKAGE",
        "LON",
        "ROM",
        41000,
        0,
        10,
        "Waitlist / sold-out package used to verify out-of-stock conflict handling.",
    ),
]


def init_db(db_path: Path | None = None, reset: bool = False) -> Path:
    """Initialize schema and seed deterministic baseline data if empty or reset=True."""
    target = db_path or get_db_path()
    conn = get_connection(target)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        if reset:
            conn.executescript(
                """
                DROP TABLE IF EXISTS audit_logs;
                DROP TABLE IF EXISTS bookings;
                DROP TABLE IF EXISTS inventory_items;
                DROP TABLE IF EXISTS users;
                """
            )
        conn.executescript(SCHEMA_SQL)

        now = utc_now_iso()
        existing_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if existing_users == 0:
            for username, email, raw_pw, full_name, role in SEED_USERS:
                salt = hashlib.sha256(username.encode("utf-8")).hexdigest()[:16]
                conn.execute(
                    """
                    INSERT INTO users (username, email, password_hash, full_name, role, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (username, email, hash_password(raw_pw, salt=salt), full_name, role, now),
                )

        existing_items = conn.execute("SELECT COUNT(*) FROM inventory_items").fetchone()[0]
        if existing_items == 0:
            for item in SEED_ITEMS:
                sku, title, category, origin, dest, price, avail, total, desc = item
                conn.execute(
                    """
                    INSERT INTO inventory_items
                    (sku, title, category, origin, destination, price_cents, available_seats, total_seats, description, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (sku, title, category, origin, dest, price, avail, total, desc, now),
                )
        conn.commit()
    finally:
        conn.close()
    return target
