# FinSight AI — Data & AI Architecture

FinSight AI combines **MongoDB Atlas** for user-isolated financial records, **ChromaDB** and **Google Gemini** (`gemini-embedding-001` & `gemini-3.5-flash-lite`) for grounded document and transaction Q&A, and optional **Redis** caching for fast repeat lookups. All financial calculations execute deterministically using **MongoDB aggregation pipelines and pure Python**.

---

## Contents

1. [MongoDB Atlas Data Model & User Isolation](#1-mongodb-atlas-data-model--user-isolation)
2. [End-to-End RAG Pipeline](#2-end-to-end-rag-pipeline)
3. [Optional Redis Cache](#3-optional-redis-cache)
4. [Analytics & Financial Math Engine](#4-analytics--financial-math-engine)

---

## 1. MongoDB Atlas Data Model & User Isolation

FinSight AI connects to MongoDB Atlas via PyMongo's async driver (`AsyncMongoClient`, `pymongo==4.19.0`) targeting `DATABASE_NAME` (default `finsight_db`). Collection names live in [collections.py](../backend/app/db/collections.py), and indexes are created automatically at startup via `ensure_indexes()` in [indexes.py](../backend/app/db/indexes.py).

### Collections, Indexes & Relationships

| Collection | Purpose | Key Fields | Indexes | Relationships |
| :--- | :--- | :--- | :--- | :--- |
| `users` | Registered accounts | `_id`, `username`, `username_lower`, `email`, `password_hash` (Argon2id), `is_active`, lockout fields, `created_at`, `last_login_at` | Unique `email`; unique `username_lower` | Root entity; `str(_id)` becomes `user_id` across all user-scoped collections |
| `sessions` | Refresh-token sessions & rotation state | `session_id`, `user_id`, `refresh_token_hash`, `revoked`, `expires_at` | Unique `session_id`; `user_id`; `refresh_token_hash`; TTL (`expireAfterSeconds=0`) on `expires_at` | References `users` via `user_id`; auto-purged on expiration |
| `transactions` | Ledger across 8 transaction types | `_id`, `user_id`, `amount`, `transaction_type`, `category`, `description`, `date`, `fingerprint`, `auto_filled` | `user_id`, `(user_id, date, _id)`, `(user_id, fingerprint)`, `(category, date, _id)`, `(type, date, _id)` | Owned by `user_id`; mirrored into ChromaDB (`txn:{user_id}:{id}`) |
| `budgets` | Category or outflow spending limits | `_id`, `user_id`, `name`, `transaction_type`, `category`, `amount`, `start_date`, `end_date` | `user_id`; `(user_id, category)` | Owned by `user_id`; evaluated against `transactions` for budget alerts |
| `financial_goals` | Savings & payoff milestones | `_id`, `user_id`, `name`, `description`, `target_amount`, `current_amount`, `target_date`, `status` | `user_id`; `(status, _id)`; `(user_id, status, _id)` | Owned by `user_id` |
| `rag_documents` | Uploaded RAG file metadata | `user_id`, `doc_id` (SHA-256 of filename), `source`, `normalized_filename`, `content_hash`, `chunk_count`, `vector_index_status` | `user_id`; unique `(user_id, normalized_filename)`; unique `(user_id, doc_id)` | Pairs MongoDB metadata with ChromaDB chunks sharing `(user_id, doc_id)` |
| `imports` | Import audit log & file deduplication | `user_id`, `filename`, `raw_file_hash`, `normalized_content_hash`, stats, timestamp | `user_id`; `(user_id, raw_file_hash)`; `(user_id, normalized_content_hash)` | Owned by `user_id`; prevents duplicate file re-imports |
| `import_staging` | Two-step (`validate` → `commit`) staging | `user_id`, `import_token`, staged rows, `created_at` | Unique `(user_id, import_token)`; TTL (`expireAfterSeconds=1800` / 30 min) on `created_at` | Temporary staging consumed by `POST /api/v1/imports/commit` |

### Three-Layer User Isolation

1. **Token-Derived Identity:** Protected endpoints extract `user_id` strictly from the validated JWT and active MongoDB session (`AuthMiddleware` + `get_current_user_id`), never from client-supplied request fields.
2. **Mandatory Repository Scoping:** Every repository (`TransactionRepository`, `BudgetRepository`, `GoalRepository`, `AnalyticsRepository`, `RAGDocumentRepository`, `ImportRepository`) wraps queries, updates, aggregations, and deletes in `build_user_scope_filter(user_id)` ([user_context.py](../backend/app/core/user_context.py)), raising `ValueError` on empty IDs.
3. **Complete Account Teardown:** Calling `DELETE /api/auth/me` (or `POST /api/auth/delete-account`) purges the user across all 8 MongoDB collections, deletes their ChromaDB vectors, and clears their Redis cache keys (`delete_user_cache`).

---

## 2. End-to-End RAG Pipeline

### RAG Ingestion & Retrieval Workflow Sketch

```text
+-----------------------------------------------------------------------------------+
|                        1. INGESTION & VECTOR INDEXING                             |
+-----------------------------------------------------------------------------------+

  [File Upload <= 10 MB]                 [Transaction Write / Import]
  (.pdf, .docx, .txt, .csv, .xlsx)       (POST / PUT / PATCH / Commit)
         |                                      |
         v                                      v
  [documents.py Parser & Chunker]        [Deterministic ID: txn:{user_id}:{id}]
   * Text: 1000 chars / 150 overlap             |
   * Tables: row-batched + repeated headers     |
         |                                      |
         +------------------+-------------------+
                            |
                            v
              [RotatingGeminiEmbeddings]
              (gemini-embedding-001 · 768-dim · batch <= 100)
                            |
                            v
              [ChromaDB Persistent Store]
              (backend/chroma_db · collection: finsight_knowledge)

+-----------------------------------------------------------------------------------+
|                     2. GROUNDED Q&A & CACHE RESOLUTION                            |
+-----------------------------------------------------------------------------------+

  [POST /api/v1/ai/rag/ask]
         |
         +---> (1) Privacy Guard (Blocks cross-user / named-person queries)
         |
         +---> (2) Standalone Query? (history == [])
                     |
                     +--- YES ---> [Redis Cache Check] ---(HIT)---> Return (cached: true)
                     |                     |
                     |                  (MISS)
                     +--- NO --------------+
                                           |
                                           v
                        (3) ChromaDB Top-K Retrieval
                            * Filter: user_id + vector_state="indexed"
                            * Pool: fetch_k = max(top_k * 3, 12), min_score >= 0.55
                                           |
                            +--------------+--------------+
                            |                             |
                   (Arithmetic Query)            (General / Doc Q&A)
                            |                             |
                            v                             v
                 (4a) Python Exact Math        (4b) Untrusted-Context Prompt
                      (AnalyticsService)            (Max 12,000 context chars)
                            |                             |
                            +--------------+--------------+
                                           |
                                           v
                        (5) Gemini 3.5 Flash-Lite (temp=0.0, max 1024 tokens)
                                           |
                                           v
                        (6) Save Grounded Answer to Redis -> Return (cached: false)
```

### Pipeline Stages & Configuration

| Stage | Implementation | Key Parameters & Rules |
| :--- | :--- | :--- |
| **1. Supported Inputs** | [documents.py](../backend/app/services/rag/documents.py) | **Documents (`<= 10 MB`):** `.pdf` (`pymupdf`; image-only scanned PDFs raise `ScannedPdfError`), `.docx` (`python-docx`), `.txt` (UTF-8), `.csv` (BOM-safe), and `.xlsx` (`openpyxl`).<br>**Transactions:** Automatically synced on write or via `python scripts/reindex_vectors.py`. |
| **2. Chunking Strategy** | [documents.py](../backend/app/services/rag/documents.py) | **Narrative text:** `RecursiveCharacterTextSplitter` with `RAG_CHUNK_SIZE=1000` and `RAG_CHUNK_OVERLAP=150`.<br>**Spreadsheets:** `_split_table_document()` batches rows up to `1000` chars, repeats headers on every chunk (`header \| row`), and caps uploads at `RAG_MAX_CHUNKS=2000`. |
| **3. Vector Embeddings** | [llm.py](../backend/app/integrations/llm.py) | `RotatingGeminiEmbeddings` calls `gemini-embedding-001` (`GEMINI_EMBEDDING_DIM=768`, L2-normalized when `< 3072`) in batches up to `100` using round-robin API key rotation (`GeminiKeyPool`). |
| **4. Vector Storage** | [vector_store.py](../backend/app/integrations/vector_store.py) | Persistent ChromaDB at `CHROMA_PERSIST_DIRECTORY` (`backend/chroma_db`), collection `finsight_knowledge`, cosine similarity (`score = 1.0 - distance`). Validates model/dimension metadata at startup. |
| **5. Privacy & Retrieval** | [answering.py](../backend/app/services/rag/answering.py) | Rejects cross-user queries (`OTHER_USER_QUERY_PATTERN`, `detect_named_person_query`) before retrieval. Queries ChromaDB with mandatory `user_id` and `vector_state="indexed"` filters, pulls `max(top_k * 3, 12)` candidates (`k` `1–10`, default `6`), deduplicates chunks, and filters out scores `< 0.55` (`RAG_MIN_SCORE`). |
| **6. Grounded Prompting** | [answering.py](../backend/app/services/rag/answering.py) | Wraps up to `12,000` context chars (`RAG_CONTEXT_MAX_CHARS`) and up to `8` history messages inside untrusted-data XML delimiters. Instructs Gemini to answer strictly from retrieved facts, cite sources, and reply `"I don't know based on the available FinSight data."` when evidence is missing. |
| **7. Hybrid Arithmetic** | [answering.py](../backend/app/services/rag/answering.py) | Pure arithmetic questions about transactions (without document keywords like `pdf`, `docx`, `txt`, `document`) calculate exact figures via `AnalyticsService` first and use Gemini (`gemini-3.5-flash-lite`, `temperature=0.0`) solely for natural phrasing. |

---

## 3. Optional Redis Cache

Implemented in [rag_cache.py](../backend/app/core/rag_cache.py) and integrated into `POST /api/v1/ai/rag/ask` ([rag.py](../backend/app/api/v1/endpoints/rag.py)):

### Cache Mechanics Summary

| Aspect | Specification |
| :--- | :--- |
| **Key Format** | Answer key: `rag:{user_id}:v{data_version}:{YYYY-MM-DD}:{sha256[:32]}`<br>Version counter: `ver:{user_id}` (TTL `max(CACHE_TTL_SECONDS * 24, 86400)`). Embedding the UTC date prevents stale relative-date answers (e.g., *"this month"*) across midnight boundaries. |
| **Query Normalization** | `normalize_question()` applies Unicode `NFC`, lowercases text, strips apostrophes, **preserves decimals inside numbers** (`12.50` != `1250`), retains currency symbols and Indic combining marks, and collapses extra spaces/punctuation. Non-default `k` or filter dates are hashed alongside the query. |
| **TTL & Disable Flag** | Default expiration is `CACHE_TTL_SECONDS=3600` (1 hour). Set `REDIS_ENABLED=false` in `backend/.env` to disable Redis completely. |
| **O(1) Invalidation** | Calling `invalidate_user_cache(user_id)` (`INCR ver:{user_id}`) immediately invalidates that user's cached answers on any write to `transactions`, `budgets`, `goals`, `imports/commit`, or `rag/documents` without affecting other users. Account deletion runs `delete_user_cache(user_id)` (`SCAN` + `DEL`). |
| **Fail-Open & Stampede Guard** | Uses `1.0s` connect/socket timeouts. Any Redis outage trips a `15.0s` circuit breaker and falls back seamlessly to live RAG without failing requests. Concurrent identical queries serialize through `_singleflight_lock` so Gemini is invoked only once. |
| **Never Cached** | Multi-turn conversations (`history` non-empty), `/ai/spending-insights`, `/ai/chat`, `/ai/extract-transaction`, and fallback, refusal, or access-denied responses. |

---

## 4. Analytics & Financial Math Engine

All financial summaries and dashboard metrics run across two deterministic layers without external dataframe libraries:

1. **MongoDB Aggregation Pipelines ([analytics.py repository](../backend/app/repositories/analytics.py)):**
   - `grouped_rows()` filters by user scope and date range (`$match`) and aggregates totals and counts (`$group` by `transaction_type` and `category`).
   - `get_date_coverage()` computes `min_date`, `max_date`, and total record `count`.
2. **Python Computation Services:**
   - **`AnalyticsService` ([analytics.py](../backend/app/services/analytics.py)):** Computes `total_income`, `total_expenses`, `balance`, `total_cash_inflow`, `total_cash_outflow`, `net_cash_flow`, net investments (`invested`, `returned`, `net_invested`), loan balances (`borrowed`, `repaid`, `lent`, `collected`), and sorted category breakdowns.
   - **Dashboard Budget Rollup ([dashboard.py](../backend/app/api/v1/endpoints/dashboard.py)):** Resolves top-level non-overlapping active budgets (`_active_budget_roots`, `_budget_covers`) against monthly transactions to calculate `allocated_budget` and `available_allocated_budget` without double-counting narrower category sub-budgets.
   - **`FinancialQAEngine` ([financial_qa.py](../backend/app/services/financial_qa.py)):** Evaluates deterministic totals, top categories, period comparisons, and budget checks over MongoDB data before passing exact figures to Gemini for phrasing.