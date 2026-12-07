# Sentinel QE Framework (`sentinel-qe-framework`)

[![Sentinel QE CI](https://github.com/yashsudheerdixit/sentinel-qe-framework/actions/workflows/ci.yml/badge.svg)](https://github.com/yashsudheerdixit/sentinel-qe-framework/actions/workflows/ci.yml)
[![Live QE Dashboard](https://img.shields.io/badge/Live_QE_Dashboard-GitHub_Pages-38bdf8?style=flat)](https://yashsudheerdixit.github.io/sentinel-qe-framework/)

> **Live QE Observability Dashboard:** https://yashsudheerdixit.github.io/sentinel-qe-framework/

A self-contained, deterministic **Quality Engineering & SDET Automation Platform** combining a realistic **Booking & Reservations System Under Test (FastAPI + SQLite + Accessible Web UI)** with a **TypeScript Playwright POM Framework**, **SQLite side-effect verification**, **WCAG 2.1 AA accessibility checks**, **concurrent Python & k6 load testing**, and an **Agentic AI Root-Cause Analysis (RCA) & Risk-Based Test Design pipeline**.

Zero reliance on external demo websites or paid API keys: every test suite, load check, chaos RCA demo, and CI gate runs deterministically offline/headless across Linux, Windows, and macOS.

---

## Architecture

```mermaid
flowchart LR
  subgraph SUT["Bundled System Under Test (sut/)"]
    UI["Accessible Web UI (/)"] --> API["FastAPI REST + JWT Auth"]
    API --> DB[("SQLite (users, inventory_items, bookings, audit_logs)")]
    API --> LOGS["Structured Logs (logs/app.jsonl + X-Request-ID)"]
    CHAOS["Chaos Toggle (CHAOS_MODE / X-Chaos-Mode)"] -.-> API
  end

  subgraph QE["Multi-Layer QE Automation (tests/ & perf/)"]
    PW["Playwright TypeScript POM\n(@e2e @api @db @a11y @negative)"] --> UI
    PW --> API
    PW --> DB
    LOAD["Load Runners\n(perf/run_load_check.py & k6)"] --> API
  end

  subgraph AI["Agentic AI QE Assistant (ai_qe/)"]
    TRIAGE["Multi-Tool RCA Agent\n(inspect_test_failure -> correlate_server_logs ->\ninspect_database_state -> classify_and_synthesize)"]
    SPEC["Spec-to-Tests Risk Designer\n(specs/booking_epic.feature)"]
    DASH["Dashboard Exporter\n(docs/data/qe_metrics.json)"]
  end

  PW -->|"reports/playwright-results.json\n+ X-Request-ID"| TRIAGE
  LOGS --> TRIAGE
  DB --> TRIAGE
  TRIAGE --> DASH
  LOAD --> DASH
  DASH --> PAGES["Static QE Dashboard (docs/index.html)"]
```

---

## Verified Execution Summary

Measured locally against the live FastAPI + SQLite SUT:

| Verification Layer | Command | Verified Result |
| --- | --- | --- |
| **TypeScript Static Check** | `npx tsc --noEmit` | 0 errors (strict mode) |
| **Python Lint** | `ruff check sut ai_qe perf` | All checks passed |
| **Pytest Unit & Chaos Suite** | `pytest ai_qe/tests -v` | **10 / 10 passed** |
| **Playwright Suite (Chromium + Firefox)** | `npx playwright test` | **24 / 24 passed** (12 Chromium + 12 Firefox across `@e2e`, `@api`, `@db`, `@a11y`, `@negative`) |
| **Concurrent Load Check** | `python perf/run_load_check.py` | **200 requests** (20 VUs × 3 cycles), **175.87 RPS**, **p50 = 55.3ms**, **p95 = 138.58ms**, **p99 = 164.26ms**, **0.0% errors** (SLA `< 250ms` **PASS**) |
| **Chaos Fault-Injection RCA** | `python -m ai_qe.run_chaos_demo` | **2 / 2** defects caught by Playwright & diagnosed (`db_inventory_leak` → `DB_INTEGRITY_BUG`, `checkout_500` → `BACKEND_500_REGRESSION`) |
| **Dashboard Metrics Export** | `python -m ai_qe.export_dashboard` | **34 / 34** total automated checks (**100.0%** pass rate) exported to `docs/data/qe_metrics.json` |

---

## Repository Structure

```text
sentinel-qe-framework/
├── sut/                     # FastAPI Booking SUT, SQLite schema, JWT auth, JSONL logging, Web UI
│   ├── app.py               # REST endpoints, X-Request-ID middleware, CHAOS_MODE fault injection
│   ├── auth.py              # HS256 JWT creation & Bearer token verification
│   ├── db.py                # Normalized SQLite tables (users, inventory_items, bookings, audit_logs)
│   ├── db_query.py          # Read-only DB query & consistency checker shared by TS & Python
│   ├── logging_config.py    # Structured JSONL logger (logs/app.jsonl)
│   └── static/              # Accessible HTML/CSS/JS SPA served at /
├── tests/                   # Strict TypeScript Playwright Automation Framework
│   ├── pages/               # POM: BasePage, LoginPage, CatalogPage, BookingsPage
│   ├── fixtures/            # Custom fixtures: apiClient, dbVerifier, bookingFactory, authenticatedPage
│   ├── e2e/                 # Full E2E booking lifecycle + negative/mocked route resilience tests
│   ├── api/                 # Strict Zod contract validation, JWT 401, 409/422, DB side effects, SLA
│   └── a11y/                # Automated WCAG 2.1 AA scans via @axe-core/playwright
├── perf/                    # Performance & scalability testing
│   ├── k6_booking_load.js   # k6 ramp-up load test script
│   └── run_load_check.py    # Zero-binary asyncio + httpx concurrent load runner (p50/p95/p99 + SLA)
├── ai_qe/                   # Agentic AI QE Assistant & Pytest suite
│   ├── triage_agent.py      # 4-tool RCA engine (Playwright JSON + logs/app.jsonl + SQLite checks)
│   ├── run_chaos_demo.py    # End-to-end Chaos fault-injection & RCA verification runner
│   ├── spec_to_tests.py     # Gherkin risk-based test plan & Playwright skeleton generator
│   ├── export_dashboard.py  # Aggregates test, perf & RCA metrics into docs/data/qe_metrics.json
│   └── tests/               # Pytest suite for SUT API, chaos triggers, RCA accuracy & test design
├── specs/                   # Gherkin feature specification (booking_epic.feature)
├── docs/                    # Dark-mode GitHub Pages QE Observability Dashboard
├── .github/workflows/ci.yml # Full GitHub Actions CI pipeline + artifact upload
├── Dockerfile & docker-compose.yml
└── Makefile
```

---

## Sample Agentic RCA Output (`reports/ai_rca_report.md`)

Running `python -m ai_qe.run_chaos_demo` triggers two isolated fault-injection scenarios (`db_inventory_leak` and `checkout_500`), catches each defect with Playwright, correlates the captured `X-Request-ID` against `logs/chaos_app.jsonl` and SQLite consistency checks, and produces Jira-ready RCA tickets:

```markdown
## Incident #1: [CRITICAL] DB_INTEGRITY_BUG: POST/GET/DELETE /api/bookings validates contract, atomic DB inventory, and audit logs
- Classification: DB_INTEGRITY_BUG
- Severity: CRITICAL
- Primary X-Request-ID: req-eba342f4f0b7
- Detected Chaos Mode: db_inventory_leak
- DB Integrity Healthy: False
- Root Cause Summary: SQLite persistence consistency violated after booking transaction:
  available_seats exceeds total_seats on 1 item(s); Inventory seat count mismatch (confirmed seats != total - available) on 1 item(s)

## Incident #2: [CRITICAL] BACKEND_500_REGRESSION: POST/GET/DELETE /api/bookings validates contract, atomic DB inventory, and audit logs
- Classification: BACKEND_500_REGRESSION
- Severity: CRITICAL
- Primary X-Request-ID: req-e3af0f9f288e
- Detected Chaos Mode: checkout_500
- DB Integrity Healthy: True
- Correlated Log Error: RuntimeError: ChaosFault[checkout_500]: Downstream reservation settlement service timed out during commit
```

---

## Deterministic vs. Live-LLM Triage Modes

- **Default (`deterministic_rules`)**: When neither `GEMINI_API_KEY` nor `GROQ_API_KEY` is set (such as in CI or offline runs), `ai_qe/triage_agent.py` and `ai_qe/spec_to_tests.py` execute deterministic evidence correlation across Playwright JSON annotations, `logs/app.jsonl`, and read-only SQLite integrity queries to classify failures (`BACKEND_500_REGRESSION`, `DB_INTEGRITY_BUG`, `API_CONTRACT_MISMATCH`, `FLAKY_LOCATOR`, `AUTH_FAILURE`) with zero flakiness or external cost.
- **Optional Live LLM Enrichment (`live_llm_gemini` / `live_llm_groq`)**: If `GEMINI_API_KEY` or `GROQ_API_KEY` is exported in the environment, the agent synthesizes an executive Jira RCA summary from the same grounded tool outputs—falling back gracefully to `deterministic_rules` if the network call fails.

---

## Quickstart

### 1. Install Dependencies
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
npm install
npx playwright install chromium firefox
```

### 2. Run All Checks
```bash
npx tsc --noEmit
ruff check sut ai_qe perf
pytest ai_qe/tests -v
npx playwright test
python perf/run_load_check.py
python -m ai_qe.run_chaos_demo
python -m ai_qe.spec_to_tests
python -m ai_qe.export_dashboard
```

### 3. Preview the SUT & QE Dashboard Locally
```bash
# Start the Booking SUT at http://127.0.0.1:8000
uvicorn sut.app:app --reload

# Serve the QE Observability Dashboard at http://127.0.0.1:8080
python -m http.server 8080 -d docs
```

### 4. Docker Compose
```bash
docker compose up --build --abort-on-container-exit
```
