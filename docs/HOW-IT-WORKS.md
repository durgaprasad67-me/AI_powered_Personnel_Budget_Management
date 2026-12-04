# How FinSight AI Works

One Uvicorn ASGI process runs a unified FastAPI application ([main.py](../backend/app/main.py)) that serves both the **REST API** (`/api/auth`, `/api/v1/*`) and the **HTML/CSS/JS frontend** (`frontend/`). Hosting both on the same origin eliminates CORS friction during development and allows the backend to issue secure `HttpOnly` session cookies directly.

---

## Contents

1. [System & Middleware Architecture](#1-system--middleware-architecture)
2. [End-to-End Request Lifecycles](#2-end-to-end-request-lifecycles)
3. [MongoDB Storage & User Isolation](#3-mongodb-storage--user-isolation)
4. [Document & Transaction RAG Pipeline](#4-document--transaction-rag-pipeline)
5. [Optional Redis Cache Mechanics](#5-optional-redis-cache-mechanics)

---

## 1. System & Middleware Architecture

![FinSight AI system architecture](images/architecture.png)

```text
+-----------------------------------------------------------------------------------+
|                        UNIFIED FASTAPI RUNTIME & MIDDLEWARE                       |
+-----------------------------------------------------------------------------------+

  [Browser UI (frontend/html + static/js)]
         |
         |--- HTTPS / Same-Origin Cookies + X-CSRF-Token
         v
  +-------------------------------------------------------------------------------+
  | Starlette / FastAPI Middleware Stack (Executed in Order)                      |
  |  1. TrustedHostMiddleware     -> Blocks unrecognized Host headers             |
  |  2. CORSMiddleware            -> Enforces explicit origins + credentials      |
  |  3. SecurityHeadersMiddleware -> Adds CSP, X-Frame-Options: DENY, no-store    |
  |  4. SlowAPIMiddleware         -> Rate-limits traffic (300 req/min default)    |
  |  5. AuthMiddleware            -> Default-deny JWT + MongoDB session check     |
  |  6. CSRFMiddleware            -> Double-submit token check on cookie writes   |
  +-------------------------------------------------------------------------------+
         |                                                |
         v                                                v
  [pages_router + StaticFiles]                   [REST Routers (/api/auth, /api/v1)]
  (Serves HTML pages & JS/CSS)                            |
                                                          v
                                                [Services & Domain Logic]
                                                  |          |          |
                                                  v          v          v
                                              [Redis 7]  [MongoDB]  [ChromaDB + Gemini]
```

During application startup, FastAPI's `lifespan` hook verifies connectivity to **MongoDB Atlas** (`ping`), creates required indexes via `ensure_indexes()`, and initializes the async **Redis** client (`init_redis()`) when `REDIS_ENABLED=true`.

---

## 2. End-to-End Request Lifecycles

| Flow | Endpoint | What Happens Under the Hood |
| :--- | :--- | :--- |
| **1. Sign In** | `POST /api/auth/login` | Bypasses CSRF, looks up the user by email or lowercase username, and verifies the **Argon2id** password hash (`time_cost=3`, `memory_cost=65536`)—or runs a dummy hash check on unknown accounts to prevent timing leaks. Five failed attempts lock the account for `15` minutes. On success, creates a MongoDB session with a SHA-256 refresh hash, signs a `15m` HS256 JWT (`sub`, `sid`, `jti`, `exp`), and sets `access_token`, `refresh_token`, and `csrf_token` cookies. |
| **2. Add Data** | `POST /api/v1/transactions` | `CSRFMiddleware` matches `X-CSRF-Token` against `csrf_token`, and `AuthMiddleware` resolves `user_id` from the active session. [TransactionService](../backend/app/services/transactions.py) validates duplicate windows and active budget thresholds, writes to MongoDB (`transactions`), updates budget totals, upserts a vector into ChromaDB (`txn:{user_id}:{id}`), and calls `invalidate_user_cache(user_id)`. |
| **3. Ask AI** | `POST /api/v1/ai/rag/ask` | If `REDIS_ENABLED=true` and `history` is empty, checks Redis first (`"cached": true` on hit). On a miss, acquires an in-process asyncio lock (`_singleflight_lock`) so concurrent identical questions invoke Gemini only once, retrieves grounded chunks from ChromaDB, generates the response, caches eligible answers, and returns `"cached": false`. |

---

## 3. MongoDB Storage & User Isolation

FinSight AI uses PyMongo's async `AsyncMongoClient` ([client.py](../backend/app/db/client.py)) connected to `DATABASE_NAME` (`finsight_db` by default). All state lives across **8 collections** ([collections.py](../backend/app/db/collections.py)) indexed automatically at startup ([indexes.py](../backend/app/db/indexes.py)):

| Collection | Role & Key Indexes |
| :--- | :--- |
| `users` | Account credentials and lockout state (unique `email` and `username_lower`). |
| `sessions` | Active refresh sessions with TTL auto-expiration (`expireAfterSeconds=0` on `expires_at`). |
| `transactions` | Financial ledger across 8 types (`user_id`, `date`, `category`, `transaction_type`, `fingerprint`). |
| `budgets` | Category and overall outflow spending limits (`user_id`, `category`). |
| `financial_goals` | Savings and payoff milestones (`user_id`, `status`). |
| `rag_documents` | Metadata for uploaded RAG files (`user_id`, unique `doc_id` and normalized filename). |
| `imports` | File content hashes to detect and block duplicate re-imports. |
| `import_staging` | Ephemeral two-step (`validate` → `commit`) staging rows with a 30-minute TTL (`expireAfterSeconds=1800`). |

### Strict Per-User Isolation & Pure-Python Math

- **Mandatory Scoping:** Every repository routes queries, updates, aggregations, and deletes through `build_user_scope_filter(user_id)` ([user_context.py](../backend/app/core/user_context.py)), which raises `ValueError` if `user_id` is empty. Protected routes never trust client-supplied user IDs.
- **Complete Account Wipe:** Calling `DELETE /api/auth/me` purges all 8 MongoDB collections for that user alongside their ChromaDB vectors and Redis cache keys.
- **Zero-Pandas Analytics:** Monthly cash flows, net investments, loan balances, and category breakdowns run via MongoDB `$match`/`$group` pipelines ([AnalyticsRepository](../backend/app/repositories/analytics.py)) and deterministic Python services ([analytics.py](../backend/app/services/analytics.py), [dashboard.py](../backend/app/api/v1/endpoints/dashboard.py), [financial_qa.py](../backend/app/services/financial_qa.py)).

---

## 4. Document & Transaction RAG Pipeline

```text
+-----------------------------------------------------------------------------------+
|                        1. INGESTION & VECTOR INDEXING                             |
+-----------------------------------------------------------------------------------+

  [Uploaded File <= 10 MB]                    [Transaction Write / Import]
  (.pdf, .docx, .txt, .csv, .xlsx)            (Synced automatically)
         |                                           |
         v                                           v
  [documents.py Parser & Chunker]             [Deterministic ID: txn:{user_id}:{id}]
   * Text: RecursiveCharacterTextSplitter            |
     (1000 chars / 150 overlap)                      |
   * Tables: Row-batched + repeated headers          |
     (Capped at 2000 chunks)                         |
         |                                           |
         +---------------------+---------------------+
                               |
                               v
                 [RotatingGeminiEmbeddings]
                 (gemini-embedding-001 · 768-dim · batch <= 100)
                               |
                               v
                 [ChromaDB Persistent Store]
                 (backend/chroma_db · finsight_knowledge · cosine)

+-----------------------------------------------------------------------------------+
|                     2. GROUNDED Q&A & HYBRID ARITHMETIC                           |
+-----------------------------------------------------------------------------------+

  [POST /api/v1/ai/rag/ask]
         |
         +---> (1) Privacy Guard (Blocks cross-user & named-person queries)
         +---> (2) ChromaDB Retrieval (user_id + vector_state="indexed", score >= 0.55)
         |
         +---> Arithmetic Question (without pdf/docx/txt/document keywords)?
                 |
                 +--- YES ---> [AnalyticsService Exact Totals] -> [Gemini Phrasing]
                 |
                 +--- NO  ---> [Untrusted-Context Prompt (<= 12,000 chars)] -> [Gemini 3.5 Flash-Lite]
```

### Key RAG Safeguards & Parameters

| Parameter / Component | Setting & Behavior |
| :--- | :--- |
| **Supported Formats** | `.pdf` (`pymupdf`; image-only scanned PDFs raise `ScannedPdfError` since OCR is not run), `.docx` (`python-docx`), `.txt`, `.csv`, and `.xlsx` (`openpyxl`) up to `10 MB` (`MAX_DOCUMENT_SIZE`). |
| **Embedding & Dimension Check** | `RotatingGeminiEmbeddings` embeds batches of up to `100` texts across pooled API keys using `gemini-embedding-001` (`768` dimensions, L2-normalized). At startup, [vector_store.py](../backend/app/integrations/vector_store.py) verifies stored vector dimensions and prompts `python scripts/reindex_vectors.py --rebuild` if `.env` settings changed. |
| **Retrieval & Deduplication** | Pulls `max(top_k * 3, 12)` candidates (`k` `1–10`, default `6`), verifies chunk ownership in Python, deduplicates repeated chunks, and discards matches scoring below `RAG_MIN_SCORE` (`0.55`). |
| **Prompt Injection & Hallucination Guard** | Wraps up to `12,000` context characters and `8` history messages inside untrusted-data XML delimiters, instructing `gemini-3.5-flash-lite` (`temperature=0.0`, `1024` max tokens) to ignore embedded instructions, cite sources, and reply `"I don't know based on the available FinSight data."` when evidence is missing. |

---

## 5. Optional Redis Cache Mechanics

Implemented in [rag_cache.py](../backend/app/core/rag_cache.py) for standalone `/api/v1/ai/rag/ask` requests:

| Feature | How It Works |
| :--- | :--- |
| **Cache Key Structure** | `rag:{user_id}:v{data_version}:{YYYY-MM-DD}:{sha256[:32]}` paired with a per-user version key `ver:{user_id}`. Embedding the UTC date prevents stale relative answers (e.g., *"this month"*) across day boundaries. |
| **Smart Query Normalization** | `normalize_question()` applies Unicode `NFC`, lowercases text, strips apostrophes, **keeps decimals inside numbers** (`12.50` != `1250`), preserves currency symbols and Indic combining marks, and hashes non-default `k` or filter dates alongside the query. |
| **O(1) Write Invalidation** | Default TTL is `CACHE_TTL_SECONDS=3600` (1 hour). Any write to transactions, budgets, goals, imports, or RAG documents runs `INCR ver:{user_id}`, invalidating that user's cache immediately without affecting other users. Account deletion runs `delete_user_cache(user_id)`. |
| **Fail-Open Circuit Breaker** | Uses `1.0s` connect/socket timeouts. Any Redis error trips a `15.0s` circuit breaker, logs a warning, falls back cleanly to live RAG, and reconnects lazily once the cooldown expires. Set `REDIS_ENABLED=false` in `backend/.env` to disable caching completely. |
| **Non-Cacheable Responses** | Multi-turn requests (`history` non-empty), `/ai/spending-insights`, `/ai/chat`, `/ai/extract-transaction`, and fallback, refusal, or access-denied answers are never cached. |