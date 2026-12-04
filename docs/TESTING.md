# FinSight AI — Testing & Code Quality

This guide covers FinSight AI's automated test suites, static code quality checks, architectural boundary enforcement, and the 33-case Redis cache audit harness.

---

## Contents

1. [Quality & Testing Workflow Overview](#1-quality--testing-workflow-overview)
2. [Development Dependencies](#2-development-dependencies)
3. [Running the Test Suite (`pytest`)](#3-running-the-test-suite-pytest)
4. [Linting, Formatting & Architecture Guards](#4-linting-formatting--architecture-guards)
5. [Redis Cache Tests & Audit Harness](#5-redis-cache-tests--audit-harness)
6. [Measuring Code Coverage](#6-measuring-code-coverage)
7. [Current Test Scope & Known Gaps](#7-current-test-scope--known-gaps)

---

## 1. Quality & Testing Workflow Overview

```text
+-----------------------------------------------------------------------------------+
|                        AUTOMATED TESTING & QA PIPELINE                            |
+-----------------------------------------------------------------------------------+

  [Developer / CI Push]
         |
         +---> (1) Offline Unit & API Suite (pytest tests -v)
         |         * Uses in-memory repository fakes (tests/fakes.py)
         |         * Skips @pytest.mark.live by default (379+ passing tests)
         |
         +---> (2) Redis Cache & Stampede Suite
         |         * Unit tests (tests/unit/test_rag_cache.py)
         |         * 33-case TCP RESP2 audit (tests/redis_audit/run_audit.py)
         |
         +---> (3) Static Code Quality & Hygiene
         |         * Bytecode compile check (compileall)
         |         * Ruff linter & formatter (F, I, TID252)
         |         * Dead-code & unused-import scan (scripts/check_code_hygiene.py)
         |
         +---> (4) Architectural Layer Contracts (import-linter)
                   * Enforces api -> services -> repositories -> db
                   * Keeps app/domain completely pure
```

---

## 2. Development Dependencies

[backend/requirements-dev.txt](../backend/requirements-dev.txt) includes `-r requirements.txt` plus the QA toolchain:

| Package | Version Pin | Role |
| :--- | :--- | :--- |
| `pytest` | `==9.1.1` | Unit, API, and live integration test runner (`backend/pytest.ini`) |
| `ruff` | `==0.17.3` | Fast Python linter (`F`, `I`, `TID252`) and code formatter ([ruff.toml](../ruff.toml)) |
| `import-linter` | `==2.15` | Enforces layered architectural boundaries ([.importlinter](../backend/.importlinter)) |
| `vulture` | `>=2.16` | Static dead-code scanner executed by [check_code_hygiene.py](../backend/scripts/check_code_hygiene.py) |
| `httpx2` | `==2.16.0` | Bundled dev HTTP package (ASGI test client uses runtime `httpx`) |

Install all runtime and development dependencies from `backend/` with `.venv` active:

```bash
pip install -r requirements-dev.txt
```

---

## 3. Running the Test Suite (`pytest`)

Test configuration is defined in [backend/pytest.ini](../backend/pytest.ini):
- `pythonpath = .`, `testpaths = tests`
- `addopts = -m "not live"` (deselects `@pytest.mark.live` tests by default so CI and local runs require zero external network calls or live API keys)

[conftest.py](../backend/tests/conftest.py) disables `.env` file loading (`Settings.model_config["env_file"] = None`), injects test-only `JWT_SECRET` and database settings, and wires up in-memory fakes from [fakes.py](../backend/tests/fakes.py).

### Run the Standard Offline Suite

| Platform / Shell | Commands |
| :--- | :--- |
| **Windows PowerShell** | `cd backend` then `..\.venv\Scripts\python.exe -m pytest tests -v` |
| **Windows Git Bash** | `cd backend` then `../.venv/Scripts/python.exe -m pytest tests -v` |
| **macOS / Linux** | `cd backend` then `../.venv/bin/python -m pytest tests -v` |

### Run Live Gemini Integration Tests (Optional)

Requires valid Gemini API credentials in `backend/.env` or your environment:

```bash
cd backend
python -m pytest tests/live -m live -v
```

---

## 4. Linting, Formatting & Architecture Guards

Run all static checks from `backend/` (matching [.github/workflows/ci.yml](../.github/workflows/ci.yml) and [.pre-commit-config.yaml](../.pre-commit-config.yaml)):

| Quality Gate | Command (Run from `backend/`) | What It Verifies |
| :--- | :--- | :--- |
| **Bytecode Compile** | `python -m compileall app` | Ensures all modules parse cleanly without syntax errors |
| **Ruff Linter** | `ruff check --select F,I,TID252 .` | Catches undefined names, unused imports, import sorting (`I001`), and banned relative imports |
| **Ruff Formatter** | `ruff format --check .` | Verifies consistent formatting across all Python files |
| **Layer Contracts** | `lint-imports` | Enforces `api > services > repositories > db` and pure `app.domain` |
| **Hygiene Audit** | `python scripts/check_code_hygiene.py` | Scans for empty `.py` files, duplicate definitions (`F401`/`F811`), and dead code (`vulture`) |
| **Boundary Guards** | `! grep -rnE '^(from\|import) (google\|pymongo\|langchain)' app/api` and `! grep -rn 'fastapi' app/services app/repositories app/domain` | Prevents SDK or framework leakage across architectural layers |

### Auto-Fix Formatting & Import Order

```bash
cd backend
ruff check --select F,I,TID252 --fix .
ruff format .
```

---

## 5. Redis Cache Tests & Audit Harness

### 5.1 Unit Tests (In-Memory Fake Redis)

Run [test_rag_cache.py](../backend/tests/unit/test_rag_cache.py) to verify query normalization, per-user version key isolation, fail-open outage handling, refusal non-caching, Unicode/Indic/decimal preservation, single-flight stampede protection, and circuit-breaker recovery:

```bash
cd backend
python -m pytest tests/unit/test_rag_cache.py -v
```

### 5.2 End-to-End 33-Case Redis Audit Harness

[run_audit.py](../backend/tests/redis_audit/run_audit.py) executes **33 audit scenarios (`T1`–`T33`)** using `redis.asyncio` over TCP against an embedded RESP2 server ([resp_harness.py](../backend/tests/redis_audit/resp_harness.py)) or a live Redis instance. Set four synthetic test credentials before running:

**Windows PowerShell:**
```powershell
$env:TEST_USER_A="auditusera"; $env:TEST_PASS_A="<AUDIT_PASS_A>"
$env:TEST_USER_B="audituserb"; $env:TEST_PASS_B="<AUDIT_PASS_B>"
cd backend
..\.venv\Scripts\python.exe -m tests.redis_audit.run_audit
```

**Windows Git Bash / macOS & Linux:**
```bash
export TEST_USER_A="auditusera" TEST_PASS_A="<AUDIT_PASS_A>"
export TEST_USER_B="audituserb" TEST_PASS_B="<AUDIT_PASS_B>"
cd backend
python -m tests.redis_audit.run_audit
```

---

## 6. Measuring Code Coverage

`pytest-cov` is optional and not pinned in `requirements-dev.txt`. Install it when you want line-by-line coverage reports:

```bash
pip install pytest-cov
cd backend
python -m pytest tests --cov=app --cov-report=term-missing
```

---

## 7. Current Test Scope & Known Gaps

| Area | Current Status & Notes |
| :--- | :--- |
| **Database & Cache Integration** | Standard `pytest` suites run against in-memory fakes ([fakes.py](../backend/tests/fakes.py)) so tests stay fast and deterministic offline. Live Redis daemon checks (`CONFIG GET maxmemory`, `allkeys-lru` eviction) require a running Redis container. |
| **Browser / JS E2E Automation** | [test_frontend_auth_ui.py](../backend/tests/unit/test_frontend_auth_ui.py) tests server-rendered HTML routes via `TestClient`. Full browser DOM automation (Playwright/Cypress) for frontend JS modules is not yet configured. |
| **Route vs. Service Coverage** | Auth, transactions, imports, and RAG have dedicated HTTP endpoint suites, while budgets, goals, reports, and spending insights are covered primarily at the service and unit layers. |
| **Static Hygiene Baseline** | `ruff check` currently flags one import-order item (`I001`) in `tests/unit/test_dashboard_budgets.py`, and `vulture` flags four symbols (`check_registration_availability`, `get_redis_client`, `budget_overlaps_month`, `cached`) that require whitelisting or cleanup. |