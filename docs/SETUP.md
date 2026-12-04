# Set Up and Run FinSight AI

This guide takes you from a fresh clone to a running **FinSight AI** server, your first transaction import, grounded RAG queries, and the test suite.

---

## Contents

1. [Setup Workflow Overview](#1-setup-workflow-overview)
2. [Prerequisites & Tool Check](#2-prerequisites--tool-check)
3. [Configure External Services](#3-configure-external-services)
4. [Install Dependencies](#4-install-dependencies)
5. [Configure `backend/.env`](#5-configure-backendenv)
6. [Launch & Verify the Server](#6-launch--verify-the-server)
7. [First-Run Walkthrough](#7-first-run-walkthrough)
8. [Running Tests & Quality Checks](#8-running-tests--quality-checks)

---

## 1. Setup Workflow Overview

```text
+-----------------------------------------------------------------------------------+
|                         5-STEP DEVELOPER SETUP WORKFLOW                           |
+-----------------------------------------------------------------------------------+

  [1. Prerequisites]      [2. Cloud Accounts]        [3. Python Environment]
  Python 3.11 + Git  ---> MongoDB Atlas M0      ---> Create backend/.venv
                          + Google AI Studio         & pip install requirements
                                                           |
                                                           v
  [5. First Walkthrough]  [4. Configure .env]
  Sign up, import CSV, <- Copy .env.example, set
  & test RAG Q&A          secrets & ping MongoDB

```

| Step | Goal | Key Action | Verification Check |
| :--- | :--- | :--- | :--- |
| **1. Tools** | Verify local runtime | Confirm 64-bit **Python 3.11** and **Git** | `python --version` prints `Python 3.11.x` |
| **2. Accounts** | Gather cloud credentials | Create free **MongoDB Atlas** cluster & **Gemini API** key | Have cluster host, DB user/pass, and API key |
| **3. Install** | Create isolated environment | Create `backend/.venv` and install `requirements.txt` | `python -m pip check` prints no broken packages |
| **4. Configure** | Set secrets & database URI | Copy `.env.example` → `backend/.env` & set `JWT_SECRET` | MongoDB ping command returns `{'ok': 1.0, ...}` |
| **5. Launch** | Start API & web UI | Run `python -m uvicorn app.main:app --port 8000` | `http://127.0.0.1:8000/health` returns `{"status":"ok"}` |

---

## 2. Prerequisites & Tool Check

- **Python 3.11 (64-bit):** Required because pinned packages (`chromadb`, `argon2-cffi`, `PyMuPDF`) rely on Python 3.11 prebuilt wheels on Windows. *(Node.js is not required.)*
- **Git & Code Editor:** For cloning the repository and editing `.env`.
- **Docker (Optional):** Only needed if you want to run local Redis caching or containerized builds.

Verify your tools in **PowerShell**, **Git Bash**, or **macOS/Linux**:

```bash
python --version
git --version
docker --version
```

> **Windows Tip:** If `python` points to Python 3.12+, install 64-bit Python 3.11 and use `py -3.11` when creating your virtual environment.

---

## 3. Configure External Services

### 3.1 MongoDB Atlas (Required)

FinSight AI constructs its `mongodb+srv://` URI from `MONGO_USER`, `MONGO_PASSWORD`, `MONGO_CLUSTER`, and `DATABASE_NAME` in [client.py](../backend/app/db/client.py).

1. Sign in to [MongoDB Atlas](https://www.mongodb.com/atlas), create a project, and deploy a free **M0** cluster.
2. Under **Database Access**, click **Add New Database User**, select password authentication, and grant read/write access to any database.
3. Under **Network Access**, click **Add IP Address** and add your current IP (or `0.0.0.0/0` temporarily for local development).
4. Under **Database → Connect → Drivers (Python)**, copy only the cluster host between `@` and `/` (for example, `cluster0.abcde.mongodb.net`).

### 3.2 Google Gemini API Key (Required for AI & RAG)

FinSight AI uses **Google Gemini** (`gemini-3.5-flash-lite` and `gemini-embedding-001` in [llm.py](../backend/app/integrations/llm.py)).

1. Open [Google AI Studio](https://aistudio.google.com/) and generate an API key.
2. *(Optional)* If you have multiple keys, configure `GEMINI_API_KEY_1`, `GEMINI_API_KEY_2`, and `GEMINI_API_KEY_3` (or comma-separated `GEMINI_API_KEYS`). [gemini_key_pool.py](../backend/app/integrations/gemini_key_pool.py) rotates them automatically with cooldowns (`65s` on rate limits, `3600s` on daily quota).

### 3.3 Redis Cache (Optional)

Redis caches repeated single-turn answers from `POST /api/v1/ai/rag/ask`. Leave `REDIS_ENABLED=false` to skip Redis completely, or start a local container with Docker:

```bash
docker run -d --name finsight-redis -p 127.0.0.1:6379:6379 redis:7-alpine redis-server --requirepass "<YOUR_REDIS_PASSWORD>"
docker exec finsight-redis redis-cli -a "<YOUR_REDIS_PASSWORD>" ping
```

Expected output: `PONG`. If Redis is stopped while `REDIS_ENABLED=true`, FinSight logs a warning and continues operating normally without caching.

---

## 4. Install Dependencies

Clone the repository and navigate into `backend/` (where `.venv` and `.env` reside):

```bash
git clone <YOUR_REPO_URL>
cd "FinSight AI/backend"
```

### Create & Activate Virtual Environment

| Platform / Shell | Commands |
| :--- | :--- |
| **Windows PowerShell** | `python -m venv .venv` then `.\.venv\Scripts\Activate.ps1` |
| **Windows Git Bash** | `python -m venv .venv` then `source .venv/Scripts/activate` |
| **macOS / Linux** | `python3.11 -m venv .venv` then `source .venv/bin/activate` |

*(If PowerShell blocks script execution, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.)*

### Install Packages & Verify Imports

```bash
python -m pip install --upgrade pip

# Runtime only:
pip install -r requirements.txt

# Or runtime + testing/linting tools (includes requirements.txt):
pip install -r requirements-dev.txt
```

Verify your environment:

```bash
python -m pip check
python -c "import fastapi, uvicorn, pymongo, google.genai, langchain_google_genai, chromadb, argon2, jwt, redis.asyncio, pydantic_settings; print('IMPORTS_OK')"
```

Expected output: `No broken requirements found.` followed by `IMPORTS_OK`.

---

## 5. Configure `backend/.env`

Copy `.env.example` to `backend/.env` (never commit `.env` to Git):

```bash
# PowerShell: Copy-Item .env.example .env
cp .env.example .env
```

Generate a cryptographically random `JWT_SECRET` (minimum 32 characters; startup fails if left empty or set to a placeholder):

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Environment Reference (`backend/.env`)

#### Core Database, Auth & Server Settings

| Variable | Required | Default / Example | Description |
| :--- | :--- | :--- | :--- |
| `MONGO_USER` | **Yes** | `<YOUR_MONGODB_USERNAME>` | MongoDB Atlas database username |
| `MONGO_PASSWORD` | **Yes** | `<YOUR_MONGODB_PASSWORD>` | Atlas password (URL-encoded automatically) |
| `MONGO_CLUSTER` | **Yes** | `<YOUR_CLUSTER>.mongodb.net` | Atlas cluster host (no `mongodb+srv://` prefix) |
| `DATABASE_NAME` | No | `finsight_db` | Target MongoDB database name |
| `JWT_SECRET` | **Yes** | Generated `>=32`-char string | Secret key signing HS256 JWT access tokens |
| `JWT_ALGORITHM` | No | `HS256` | JWT signing algorithm |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | No | `15` | Access token cookie lifetime (minutes) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | No | `7` | Refresh session lifetime without Remember Me |
| `REMEMBER_ME_DAYS` | No | `30` | Refresh session lifetime with Remember Me |
| `ENV` | No | `dev` | Enables Swagger UI (`/docs`) and ReDoc (`/redoc`) when `dev` |
| `COOKIE_SECURE` | No | `false` | Set `true` behind HTTPS in production |
| `ALLOWED_ORIGINS` | No | `http://localhost:8000,...` | Comma-separated allowed CORS origins |
| `TRUSTED_HOSTS` | No | `["localhost","127.0.0.1",...]` | JSON array of allowed `Host` headers (must be JSON list syntax) |

#### Gemini AI, ChromaDB & RAG Settings

| Variable | Required | Default / Example | Description |
| :--- | :--- | :--- | :--- |
| `GEMINI_API_KEY_1`..`3` | For AI | `<YOUR_GEMINI_API_KEY_1>` | Pooled Gemini keys (checked before `GEMINI_API_KEYS`) |
| `GEMINI_API_KEYS` | Alt | `""` | Comma-separated list of Gemini API keys |
| `GEMINI_API_KEY` | Alt | `None` | Single-key fallback |
| `GEMINI_MODEL` | No | `gemini-3.5-flash-lite` | Model used for insights and RAG answers |
| `GEMINI_REQUEST_TIMEOUT_SECONDS` | No | `30.0` | HTTP request timeout for Gemini calls |
| `GEMINI_MAX_OUTPUT_TOKENS` | No | `1024` | Max output tokens per completion |
| `GEMINI_EMBEDDING_MODEL` | No | `gemini-embedding-001` | Embedding model for ChromaDB vectors |
| `GEMINI_EMBEDDING_DIM` | No | `768` | Embedding vector dimension (`128`–`3072`) |
| `GEMINI_EMBEDDING_BATCH_SIZE` | No | `100` | Texts per embedding batch (`1`–`100`) |
| `CHROMA_PERSIST_DIRECTORY` | No | `./chroma_db` | On-disk ChromaDB directory (`/data/chroma` in Docker) |
| `CHROMA_COLLECTION_NAME` | No | `finsight_knowledge` | ChromaDB collection name |
| `RAG_TOP_K` | No | `6` (`.env.example`: `4`) | Default number of retrieved chunks |
| `RAG_MIN_SCORE` | No | `0.55` (`.env.example`: `0.60`) | Minimum cosine similarity threshold (`0.0`–`1.0`) |
| `RAG_CHUNK_SIZE` | No | `1000` | Max characters per text/table chunk |
| `RAG_CHUNK_OVERLAP` | No | `150` | Overlapping characters between adjacent chunks |
| `RAG_MAX_CHUNKS` | No | `2000` | Max chunks permitted per uploaded document |
| `RAG_CONTEXT_MAX_CHARS` | No | `12000` | Max context characters sent to Gemini |
| `RAG_DEBUG_CONTEXT` | No | `false` | Logs raw questions and retrieved chunks at `DEBUG` level |

#### Redis Cache & Transaction Guardrails

| Variable | Default / Example | Description |
| :--- | :--- | :--- |
| `REDIS_ENABLED` | `false` | Set `true` to enable Redis RAG answer caching |
| `REDIS_URL` | `redis://:<YOUR_REDIS_PASSWORD>@127.0.0.1:6379/0` | Redis connection URI when enabled |
| `CACHE_TTL_SECONDS` | `3600` | Cache entry TTL in seconds |
| `REDIS_PASSWORD` | `<YOUR_REDIS_PASSWORD>` | Password passed to `redis:7-alpine` in Docker Compose |
| `MAX_INFLOW_AMOUNT` | `100000000.0` | Maximum allowed single inflow transaction |
| `MAX_OUTFLOW_AMOUNT_WITHOUT_BUDGET` | `100000000.0` | Maximum outflow without an active budget |
| `TRANSACTION_DATE_FLOOR_YEARS` | `10` | Oldest permitted transaction date window (years) |
| `CATEGORY_MIN_LENGTH` / `MAX_LENGTH` | `2` / `30` | Allowed category name character bounds |
| `DESCRIPTION_MAX_LENGTH` | `200` | Maximum transaction description length |
| `DUPLICATE_WINDOW_SECONDS` | `5.0` | Rapid double-submit deduplication window |
| `DUPLICATE_ALLOWED_COUNT` / `RATIO` | `2` / `0.50` | Import duplicate confirmation thresholds |

### Test MongoDB Atlas Connectivity

Run this quick ping from `backend/` with `.venv` active:

```bash
python -c "import asyncio; from app.db.client import get_database, close_database; async def t(): print(await get_database().command('ping')); await close_database(); asyncio.run(t())"
```

Expected output: `{'ok': 1.0, ...}`.

---

## 6. Launch & Verify the Server

If `REDIS_ENABLED=true`, ensure your Redis container is running (`docker start finsight-redis`). Start Uvicorn from `backend/`:

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

*(Add `--reload --reload-dir app` during active code edits. FastAPI serves both the REST API and the `frontend/` UI on port `8000`.)*

| Endpoint | URL | Expected Result |
| :--- | :--- | :--- |
| **Health Check** | `http://127.0.0.1:8000/health` | `{"status":"ok"}` |
| **Web Application** | `http://127.0.0.1:8000/` | FinSight AI Sign-In screen |
| **Swagger API Docs** | `http://127.0.0.1:8000/docs` | Interactive OpenAPI explorer (`ENV=dev` only) |

Press `Ctrl+C` in the terminal to stop the server cleanly.

---

## 7. First-Run Walkthrough

1. **Create an Account:** Open `http://127.0.0.1:8000/signup`, register a user, and sign in at `http://127.0.0.1:8000/` to reach `/dashboard`.
2. **Import Sample Transactions:** Navigate to `/imports`, upload [`data/transactions_sample.csv`](../data/transactions_sample.csv), and click **Upload and import** (supports `.csv`, `.xlsx`, `.xls`, `.pdf`, `.docx`, and `.txt` up to `5 MB` and `500` rows).
3. **Explore Ledger & Insights:** Inspect `/transactions` to filter or edit records, then visit `/insights` and ask `"Where am I spending most?"` to test live spending analysis.

![FinSight AI transactions ledger](images/05-logs-screen.png)

4. **Test Document RAG & Redis Caching:** From the repository root (with `REDIS_ENABLED=true`), upload [`data/budget-guide.txt`](../data/budget-guide.txt) and send the same standalone question twice:

```bash
curl -s -c cookies.txt -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"identifier":"<YOUR_DEMO_USERNAME>","password":"<YOUR_DEMO_PASSWORD>"}'
CSRF=$(awk '$6=="csrf_token"{print $7}' cookies.txt)

curl -s -b cookies.txt -X POST http://127.0.0.1:8000/api/v1/ai/rag/documents \
  -H "X-CSRF-Token: $CSRF" -F "file=@data/budget-guide.txt"

BODY='{"question":"What are the budgeting guidelines for groceries?","k":6,"history":[]}'
curl -s -b cookies.txt -X POST http://127.0.0.1:8000/api/v1/ai/rag/ask \
  -H "Content-Type: application/json" -H "X-CSRF-Token: $CSRF" -d "$BODY"
curl -s -b cookies.txt -X POST http://127.0.0.1:8000/api/v1/ai/rag/ask \
  -H "Content-Type: application/json" -H "X-CSRF-Token: $CSRF" -d "$BODY"
```

The first response returns `"cached": false`, and the second returns `"cached": true`. To reset your test account at any time, open your profile avatar in the header and click **Delete account**.

---

## 8. Running Tests & Quality Checks

The test suite runs offline using in-memory repository fakes (`tests/fakes.py`) and skips `@pytest.mark.live` by default (`pytest.ini`). Ensure `requirements-dev.txt` is installed, then run from `backend/`:

```bash
# Run unit & API test suites
python -m pytest tests -v

# Run Redis cache unit tests
python -m pytest tests/unit/test_rag_cache.py -v

# Run linting, formatting & architectural boundary checks
ruff check --select F,I,TID252 .
ruff format --check .
lint-imports
python scripts/check_code_hygiene.py
```

### Optional 33-Case Redis Audit Harness

To run the full TCP RESP2 audit suite (`backend/tests/redis_audit/run_audit.py`), export four synthetic test credentials and execute:

```bash
export TEST_USER_A="auditusera" TEST_PASS_A="<AUDIT_PASS_A>" TEST_USER_B="audituserb" TEST_PASS_B="<AUDIT_PASS_B>"
python -m tests.redis_audit.run_audit
```

*(See [TESTING.md](TESTING.md) for detailed coverage notes, live Gemini test flags, and vector reindexing utilities.)*