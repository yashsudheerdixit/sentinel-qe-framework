"""Pytest fixtures and session summary exporter for Sentinel QE."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from sut.app import app
from sut.db import init_db

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture()
def sut_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Provide an isolated SQLite DB and JSONL log path for each test."""
    db_path = tmp_path / "test_sentinel.db"
    log_path = tmp_path / "test_app.jsonl"
    monkeypatch.setenv("SENTINEL_DB_PATH", str(db_path))
    monkeypatch.setenv("SENTINEL_LOG_PATH", str(log_path))
    monkeypatch.setenv("CHAOS_MODE", "none")
    init_db(db_path, reset=True)
    return {"db_path": db_path, "log_path": log_path}


@pytest.fixture()
def client(sut_env: dict[str, Path]) -> Iterator[TestClient]:
    """Return a FastAPI TestClient wired to an isolated test DB and log file."""
    with TestClient(app) as test_client:
        yield test_client


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Persist machine-readable pytest summary for the QE observability dashboard."""
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is None:
        return
    passed = len(reporter.stats.get("passed", []))
    failed = len(reporter.stats.get("failed", [])) + len(reporter.stats.get("error", []))
    skipped = len(reporter.stats.get("skipped", []))
    total = passed + failed + skipped

    out_path = REPO_ROOT / "reports" / "pytest_summary.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(
            {
                "total": total,
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "exit_status": exitstatus,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
