# Sentinel QE Framework (`sentinel-qe-framework`)

**Deterministic, multi-layer SDET & Quality Engineering platform pairing a live FastAPI + SQLite System Under Test with TypeScript Playwright POMs, WCAG 2.1 AA a11y checks, concurrent load testing, and Agentic AI root-cause analysis.**

[Live QE Dashboard](https://yashsudheerdixit.github.io/sentinel-qe-framework/) | [Live Playwright HTML Report](https://yashsudheerdixit.github.io/sentinel-qe-framework/playwright-report/) | [Preview Screenshots](#demo-preview) | [![Sentinel QE CI](https://github.com/yashsudheerdixit/sentinel-qe-framework/actions/workflows/ci.yml/badge.svg)](https://github.com/yashsudheerdixit/sentinel-qe-framework/actions/workflows/ci.yml)

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat&logo=python&logoColor=white) ![TypeScript](https://img.shields.io/badge/TypeScript-Playwright%20POM-3178C6?style=flat&logo=typescript&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-SQLite%20SUT-009688?style=flat) ![k6](https://img.shields.io/badge/Performance-k6%20%2B%20httpx-7D64FF?style=flat)

<a id="demo-preview"></a>

![Sentinel QE Observability Dashboard](docs/assets/qe-dashboard.png)

> Live GitHub Pages deployment: **QE Observability Dashboard** (`https://yashsudheerdixit.github.io/sentinel-qe-framework/`) + interactive **Playwright HTML Test Report** (`https://yashsudheerdixit.github.io/sentinel-qe-framework/playwright-report/`).

---

## Problem & Engineering Highlights

Recruiters and SDET teams rarely want to configure fragile external test websites just to inspect automation architecture. **Sentinel QE** eliminates flakiness and vendor lock-in:

- **Full-Stack System Under Test (`sut/`):** Self-contained FastAPI + SQLite booking service (`users`, `inventory_items`, `bookings`, `audit_logs`) with HS256 JWT auth, `X-Request-ID` request tracing, structured `logs/app.jsonl`, and toggleable fault injection (`CHAOS_MODE` / `X-Chaos-Mode`).
- **Modular Playwright TypeScript POM (`tests/`):** Strict TypeScript Page Object Models (`BasePage`, `LoginPage`, `CatalogPage`, `BookingsPage`), Zod contract assertions (`bookings-api.spec.ts`), direct SQLite inventory/audit-log verification (`dbVerifier.ts`), and automated WCAG 2.1 AA scans (`@axe-core/playwright`).
- **Dual Performance Runners (`perf/`):** Cross-platform `asyncio` + `httpx` concurrent load harness (`perf/run_load_check.py`) alongside `perf/k6_booking_load.js` enforcing `p95 < 250ms` and `0%` error SLAs.
- **Agentic AI Triage & Risk-Based Test Design (`ai_qe/`):** Correlates failing Playwright traces (`X-Request-ID`) with `logs/app.jsonl` and read-only SQLite consistency checks to auto-classify regressions (`DB_INTEGRITY_BUG`, `BACKEND_500_REGRESSION`, `AUTH_FAILURE`)—running deterministically offline by default or with optional Gemini/Groq LLM synthesis.
- **Static Observability & Report Publishing (`docs/`):** Automated export of metrics (`docs/data/qe_metrics.json`) and Playwright HTML reports (`docs/playwright-report/`) hosted cleanly on GitHub Pages.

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
    TRIAGE["Multi-Tool RCA Agent\n(Playwright JSON -> JSONL Logs ->\nSQLite Consistency -> Jira RCA)"]
    SPEC["Spec-to-Tests Designer\n(specs/booking_epic.feature)"]
    DASH["Dashboard Exporter\n(docs/data/qe_metrics.json)"]
  end

  PW -->|"reports/playwright-results.json\n+ X-Request-ID"| TRIAGE
  LOGS --> TRIAGE
  DB --> TRIAGE
  TRIAGE --> DASH
  LOAD --> DASH
  DASH --> PAGES["GitHub Pages (docs/index.html & playwright-report/)"]
```

---

## Verified Test & CI Output

Measured against the live local FastAPI + SQLite SUT:

| Verification Layer | Command | Verified Result |
| --- | --- | --- |
| **TypeScript Static Check** | `npx tsc --noEmit` | `0` errors (strict mode) |
| **Python Lint** | `ruff check sut ai_qe perf` | All checks passed |
| **Pytest Unit & Chaos Suite** | `pytest ai_qe/tests -v` | **10 / 10 passed** (`0.52s`) |
| **Playwright Suite (Chromium + Firefox)** | `npx playwright test` | **24 / 24 passed** (`23.1s`: 12 Chromium + 12 Firefox across `@e2e`, `@api`, `@db`, `@a11y`, `@negative`) |
| **Concurrent Load Check** | `python perf/run_load_check.py` | **200 requests**, **189.44 RPS**, `p50 = 51.67ms`, `p95 = 109.16ms`, `p99 = 133.94ms`, **0.0% errors** (`SLA < 250ms PASS`) |
| **Chaos Fault-Injection RCA** | `python -m ai_qe.run_chaos_demo` | **2 / 2** defects caught & diagnosed (`db_inventory_leak` → `DB_INTEGRITY_BUG`, `checkout_500` → `BACKEND_500_REGRESSION`) |
| **Dashboard Metrics Export** | `python -m ai_qe.export_dashboard` | **34 / 34** automated checks (**100.0%** pass rate) exported to `docs/data/qe_metrics.json` |

![Sentinel QE Playwright HTML Test Report](docs/assets/playwright-report.png)

---

## Quick Start

1. **Clone & install dependencies:**
   ```bash
   git clone https://github.com/yashsudheerdixit/sentinel-qe-framework.git
   cd sentinel-qe-framework
   python -m venv .venv && pip install -r requirements.txt
   npm install && npx playwright install chromium firefox
   ```
2. **Configure optional environment variables:**
   ```bash
   cp .env.example .env
   ```
   *(All SUT, Playwright, Pytest, load tests, and deterministic RCA run out of the box with zero API keys.)*
3. **Run the full verification suite or preview the dashboard:**
   ```bash
   pytest ai_qe/tests -v && npx playwright test
   python -m http.server 8080 -d docs
   ```
