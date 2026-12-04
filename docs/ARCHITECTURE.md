# FinSight AI — Architecture & Technology Stack

FinSight AI is a layered personal finance and spending intelligence platform built with **FastAPI**, **MongoDB Atlas**, **ChromaDB**, and **Google Gemini**, with optional **Redis** caching for single-turn RAG queries.

> **Implementation Note:** While the high-level diagram illustrates general analytics and LLM concepts, FinSight AI executes all financial aggregations using **MongoDB pipelines and pure Python** (without Pandas) and uses **Google Gemini** (`gemini-3.5-flash-lite` and `gemini-embedding-001`) for insights and vector embeddings.

## Contents

1. [System Architecture Overview](#1-system-architecture-overview)
2. [Project Structure](#2-project-structure)
3. [Core Building Blocks](#3-core-building-blocks)
4. [End-to-End Request Workflows](#4-end-to-end-request-workflows)
5. [Technology Stack](#5-technology-stack)

---

## 1. System Architecture Overview

<p align="center">
  <img src="images/architecture.png" alt="FinSight AI System Architecture" width="900">
</p>

One Uvicorn ASGI process runs a unified FastAPI application that serves both the **REST API** (`/api/auth`, `/api/v1/*`) and the **server-rendered frontend** (`frontend/html` + `frontend/static`). Serving both from the same origin eliminates CORS friction during local development and enables secure `HttpOnly` cookie authentication.

```text
+-----------------------------------------------------------------------------------+
|                            SYSTEM ARCHITECTURE SKETCH                             |
+-----------------------------------------------------------------------------------+

  [Browser UI: HTML5 · CSS3 · JS]
         |
         |--- HTTPS / Cookies + X-CSRF-Token
         v
  [FastAPI Middleware Stack]
  (TrustedHost -> CORS -> SecurityHeaders -> SlowAPI -> Auth -> CSRF)
         |
         +---> [pages_router + StaticFiles] ---------> Serves HTML Pages & Assets
         |
         +---> [FastAPI Routers (/api/auth, /api/v1/*)]
                      |
                      |--- Pydantic v2 Validation
                      v
               [Services & Pure Domain Layer]
               (Analytics · Budgets · Goals · Txns · Imports · RAG)
                      |
                      +---> [Optional Redis 7] ------> Fail-Open Single-Turn Cache
                      |
                      +---> [Repositories] ----------> [MongoDB Atlas (finsight_db)]
                      |
                      +---> [Vector & AI Layer] -----> [ChromaDB (finsight_knowledge)]
                                                       [Google Gemini API (Key Pool)]
```

### Architectural Layer Boundaries

Enforced automatically in CI via `import-linter` (`backend/.importlinter`):

1. **API Layer (`app/api`)** — Handles HTTP routing, request parsing, and response serialization. Never imports database drivers (`pymongo`), vector stores, or LLM SDKs directly.
2. **Services & Domain Layer (`app/services`, `app/domain`)** — Encapsulates business rules, budget threshold math, duplicate detection, and RAG orchestration. Completely decoupled from FastAPI HTTP primitives.
3. **Repositories & Integrations (`app/repositories`, `app/db`, `app/integrations`)** — Manages MongoDB Atlas CRUD/aggregations, ChromaDB vector persistence, and multi-key Gemini API rotation.

---

## 2. Project Structure

Clean repository layout excluding generated runtime caches (`__pycache__`, `.venv`, `.pytest_cache`, `chroma_db`):

```text
FinSight AI/
├── .github/
│   └── workflows/
│       └── ci.yml                      # Automated tests, Ruff, import-linter & Docker build
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── pages.py                # Server-rendered HTML page routes (/, /dashboard, etc.)
│   │   │   └── v1/
│   │   │       ├── router.py           # Aggregates all /api/v1 routers
│   │   │       └── endpoints/          # auth, transactions, budgets, goals, imports, reports, dashboard, analytics, ai, rag, health
│   │   ├── core/
│   │   │   ├── config.py               # Typed pydantic-settings environment configuration
│   │   │   ├── middleware.py           # Auth, CSRF, SecurityHeaders & rate-limit middlewares
│   │   │   ├── rag_cache.py            # Fail-open async Redis cache & single-flight lock
│   │   │   ├── security.py             # Argon2id password hashing & HS256 JWT helpers
│   │   │   └── user_context.py         # Mandatory per-user query isolation filter
│   │   ├── db/
│   │   │   ├── client.py               # AsyncMongoClient connection lifecycle
│   │   │   ├── collections.py          # Centralized MongoDB collection names
│   │   │   └── indexes.py              # Startup index & TTL index creation
│   │   ├── domain/                     # Pure-Python transaction rules, duplicate detection & budget math
│   │   ├── integrations/
│   │   │   ├── gemini_key_pool.py      # Multi-key Gemini API rotation & cooldown management
│   │   │   ├── llm.py                  # Gemini chat & embedding wrappers
│   │   │   └── vector_store.py         # ChromaDB persistent store & cosine similarity search
│   │   ├── repositories/               # User-scoped MongoDB data access layer
│   │   ├── schemas/                    # Pydantic v2 request/response contracts
│   │   ├── services/
│   │   │   ├── analytics.py            # Cash-flow, savings & category breakdowns
│   │   │   ├── financial_qa.py         # Deterministic financial arithmetic engine
│   │   │   ├── importing.py            # CSV, Excel, PDF, DOCX & TXT parser/validator
│   │   │   └── rag/
│   │   │       ├── documents.py        # Text & table chunking pipeline
│   │   │       └── answering.py        # Grounded RAG retrieval & prompt assembly
│   │   └── main.py                     # FastAPI application entrypoint & lifespan hooks
│   ├── scripts/
│   │   ├── check_code_hygiene.py       # Dead-code & unused-import audit
│   │   ├── check_rag_and_indexes.py    # MongoDB & ChromaDB consistency check
│   │   ├── reindex_vectors.py          # Rebuilds ChromaDB embeddings from MongoDB
│   │   └── seed_sample_data.py         # Populates sample records
│   ├── tests/
│   │   ├── fakes.py                    # In-memory repository fakes for offline testing
│   │   ├── live/                       # Live Gemini API connectivity tests
│   │   ├── redis_audit/                # 33-case Redis cache & stampede audit suite
│   │   └── unit/                       # Unit & API endpoint test suites
│   ├── .env.example                    # Environment variable template
│   ├── .importlinter                   # Architectural layer boundary rules
│   ├── Dockerfile                      # Production Python 3.11 container definition
│   ├── pytest.ini                      # Pytest markers & default test configuration
│   ├── requirements.txt                # Runtime Python dependencies
│   └── requirements-dev.txt            # Testing, linting & static analysis dependencies
├── data/                               # Sample CSV, Excel, PDF, DOCX & TXT datasets
├── deployment/
│   └── docker-compose.yml              # Multi-container backend + internal Redis 7 stack
├── docs/
│   ├── images/                         # Architecture & UI screenshots (architecture.png, etc.)
│   ├── API.md                          # REST endpoints, auth & curl examples
│   ├── ARCHITECTURE.md                 # System design & tech stack
│   ├── DATA-AND-AI.md                  # MongoDB schema, RAG pipeline & Redis cache
│   ├── DEPLOYMENT.md                   # Docker Compose, security & CI/CD
│   ├── HOW-IT-WORKS.md                 # Request lifecycle walkthrough
│   ├── SETUP.md                        # Local environment setup guide
│   ├── TESTING.md                      # Test suites, linters & quality checks
│   ├── TROUBLESHOOTING.md              # Common errors & fixes
│   └── USER-GUIDE.md                   # End-user application walkthrough
├── frontend/
│   ├── html/                           # Multi-page HTML5 views (login, dashboard, transactions, etc.)
│   └── static/                         # CSS stylesheets & modular JS clients (api.js, auth.js, app.js)
└── README.md                           # Project overview & quickstart
```

---

## 3. Core Building Blocks

| Building Block | Location | Responsibility |
| :--- | :--- | :--- |
| **Frontend Workspace** | `frontend/html/`, `frontend/static/` | Server-served HTML5/CSS3/JS UI with automatic cookie handling, `X-CSRF-Token` header injection, and live session expiration tracking. |
| **ASGI Server & App** | `backend/app/main.py` | Runs FastAPI `1.0.0` via Uvicorn, registers global exception handlers, and manages startup/shutdown hooks (MongoDB ping, index creation, Redis connection). |
| **Security Middleware** | `backend/app/core/middleware.py` | Enforces `TrustedHost`, explicit `CORS`, strict `SecurityHeaders` (`CSP`, `X-Frame-Options: DENY`, `no-store`), `SlowAPI` rate limits (`300/min`), default-deny `Auth`, and double-submit `CSRF`. |
| **Auth & Sessions** | `backend/app/core/security.py`, `endpoints/auth.py` | Hashes passwords with **Argon2id**, issues short-lived HS256 JWTs (`15m`), rotates MongoDB-backed refresh sessions, and locks accounts after 5 failed attempts. |
| **Domain & Analytics** | `backend/app/domain/`, `services/analytics.py` | Pure-Python financial classification, cash-flow/investment/loan aggregation, duplicate detection, and budget threshold alerts. |
| **RAG & Vector Search** | `services/rag/`, `integrations/` | Parses `.pdf`, `.docx`, `.txt`, `.csv`, and `.xlsx` files, chunks text/tables, generates 768-dim embeddings via `gemini-embedding-001`, stores vectors in ChromaDB, and answers grounded prompts via `gemini-3.5-flash-lite`. |
| **MongoDB Atlas Store** | `backend/app/db/`, `repositories/` | Async PyMongo (`AsyncMongoClient`) managing 8 collections in `finsight_db` with mandatory `user_id` isolation and TTL indexes (`sessions`, `import_staging`). |
| **Optional Redis Cache** | `backend/app/core/rag_cache.py` | Fail-open `redis.asyncio` cache for standalone `/api/v1/ai/rag/ask` queries with `1s` timeouts, `15s` circuit breaker, single-flight lock, and automatic invalidation on data writes. |
| **CI/CD & Containers** | `backend/Dockerfile`, `deployment/docker-compose.yml`, `.github/workflows/ci.yml` | Packages the backend with internal-only `redis:7-alpine` (`allkeys-lru`, `128mb`) and runs automated tests, linting, layer checks, and container builds on every push. |

---

## 4. End-to-End Request Workflows

### 4.1 Authentication & Session Flow (`POST /api/auth/login`)

```text
  [Browser / Client]
         |
         |--- POST /api/auth/login (identifier, password, remember_me)
         |         |---> [CSRFMiddleware] Exempt login path passes through
         |         |---> [Auth Endpoint]  Looks up user by email or lowercase username
         |         |---> [Argon2id]       Verifies password hash (dummy hash on miss)
         |         |---> [MongoDB]        Inserts session with SHA-256 refresh hash & TTL
         |
         |<-- 200 OK + Sets 3 Cookies:
               * access_token  (HttpOnly, 15 min JWT)
               * refresh_token (HttpOnly, 7d or 30d)
               * csrf_token    (Readable by JS for X-CSRF-Token headers)
```

### 4.2 Data Write & Cache Invalidation Flow (`POST /api/v1/transactions`)

```text
  [POST /api/v1/transactions]
         |
         +---> (1) Verify CSRF & JWT Session   (X-CSRF-Token + active MongoDB session)
         |
         +---> (2) Pydantic & Domain Rules     (Schema check, duplicate window, budget limit)
         |
         +---> (3) Persist to MongoDB          (Insert transaction + update budget spent_amount)
         |
         +---> (4) Upsert Vector in ChromaDB   (source_type="transaction", txn:{user_id}:{id})
         |
         +---> (5) Invalidate User Cache       (INCR ver:{user_id} in Redis -> O(1) invalidation)
```

### 4.3 RAG Question & Cache Resolution Flow (`POST /api/v1/ai/rag/ask`)

```text
  [POST /api/v1/ai/rag/ask]
         |
         +---> Privacy & Input Guard (Blocks cross-user / named-person queries)
         |
         +---> Standalone Query? (history is empty)
                 |
                 +--- NO  ---> Run RAG Pipeline Directly (uncached)
                 |
                 +--- YES ---> Check Redis Cache: rag:{user_id}:v{ver}:{date}:{hash}
                                 |
                                 +--- HIT  ---> Return Answer ("cached": true)
                                 |
                                 +--- MISS ---> Acquire Single-Flight Lock
                                                  |
                                                  v
                                        [Retrieve Top-K User Chunks from ChromaDB]
                                                  |
                                         +--------+--------+
                                         |                 |
                                (Pure Arithmetic)   (General / Doc Q&A)
                                         |                 |
                                         v                 v
                               [Python Exact Math]  [Gemini 3.5 Flash-Lite]
                                         |                 |
                                         +--------+--------+
                                                  |
                                                  v
                                        [Save Grounded Answer in Redis]
                                                  |
                                                  v
                                        Return Answer ("cached": false)
```

---

## 5. Technology Stack

| Layer | Technology | Version | Purpose |
| :--- | :--- | :--- | :--- |
| **Runtime** | Python | `3.11` | Backend execution environment |
| **Web Framework** | FastAPI + Uvicorn | `0.159.1` / `0.54.0` | Async REST API, OpenAPI docs & static serving |
| **Validation & Config** | Pydantic v2 + `pydantic-settings` | `2.16.2` | Strict schema validation & `.env` configuration |
| **Security & Auth** | `argon2-cffi` + `PyJWT` + `slowapi` | `25.1.0` / `2.15.1` / `0.1.10` | Argon2id hashing, HS256 JWTs & rate limiting |
| **Primary Database** | MongoDB Atlas (`pymongo`) | `4.19.0` | Async document storage & aggregation pipelines |
| **AI & Orchestration** | `google-genai` + `langchain-*` | `2.34.0` / `1.7.1` | Gemini LLM (`gemini-3.5-flash-lite`) & embeddings |
| **Vector Database** | ChromaDB (`langchain-chroma`) | `1.5.9` / `1.1.0` | Persistent cosine-similarity vector store |
| **Document Parsers** | `PyMuPDF`, `python-docx`, `openpyxl`, `xlrd` | `2.0` / `1.2.0` / `3.1.5` / `2.0.2` | Multi-format ingestion (`.pdf`, `.docx`, `.xlsx`, `.xls`) |
| **Caching** | Redis (`redis.asyncio`) | `8.2.0` (`redis:7-alpine`) | Optional fail-open single-turn RAG answer cache |
| **Frontend** | HTML5, CSS3, Vanilla JavaScript | ES6+ | Multi-page dashboard, charts & API client |
| **Testing & QA** | `pytest`, `ruff`, `import-linter`, `vulture` | `9.1.1` / `0.17.3` / `2.15` / `2.16+` | Unit/API tests, linting, layer contracts & hygiene |
| **DevOps** | Docker, Docker Compose, GitHub Actions | — | Containerized deployment & automated CI pipeline |