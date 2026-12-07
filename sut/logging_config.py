"""Structured JSONL request and error logging for SUT observability."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LOG_PATH = BASE_DIR / "logs" / "app.jsonl"


def get_log_path() -> Path:
    """Resolve the active JSONL log file path from environment or default."""
    env_path = os.environ.get("SENTINEL_LOG_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_LOG_PATH


def write_log_event(
    *,
    level: str,
    event: str,
    request_id: str,
    method: str | None = None,
    path: str | None = None,
    status_code: int | None = None,
    duration_ms: float | None = None,
    chaos_mode: str = "none",
    user_id: int | None = None,
    error: str | None = None,
    traceback_text: str | None = None,
    extra: dict[str, Any] | None = None,
    log_path: Path | None = None,
) -> None:
    """Append a single structured JSON log record to logs/app.jsonl."""
    target = log_path or get_log_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level.upper(),
        "event": event,
        "request_id": request_id,
        "chaos_mode": chaos_mode,
    }
    if method is not None:
        record["method"] = method
    if path is not None:
        record["path"] = path
    if status_code is not None:
        record["status_code"] = status_code
    if duration_ms is not None:
        record["duration_ms"] = round(duration_ms, 2)
    if user_id is not None:
        record["user_id"] = user_id
    if error is not None:
        record["error"] = error
    if traceback_text is not None:
        record["traceback"] = traceback_text
    if extra:
        record["extra"] = extra

    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
