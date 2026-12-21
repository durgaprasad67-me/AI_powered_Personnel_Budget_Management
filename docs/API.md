# FinSight AI — API Reference

FinSight AI provides a unified REST API exposing **56 operations across 41 paths** under `/api/auth` and `/api/v1`. Every protected route enforces session authentication, CSRF verification, and rate limiting.

> **Interactive Testing & Reference:** When running locally with `ENV=dev`, open **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)** for Swagger UI or **[http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)** for ReDoc.

---

## Contents

1. [Authentication & Security Flow](#1-authentication--security-flow)
2. [End-to-End Feature Workflows](#2-end-to-end-feature-workflows)
3. [Endpoint Reference](#3-endpoint-reference)
4. [Quickstart `curl` Workflows](#4-quickstart-curl-workflows)
5. [Error Responses & Status Codes](#5-error-responses--status-codes)

---

## 1. Authentication & Security Flow

All endpoints are **protected by default**. Only health checks and public auth routes (`register`, `login`, `logout`, `reset-password`, `forgot-password`) bypass login verification. Requests pass through three sequential middleware layers:

1. **`SlowAPIMiddleware`** — Caps traffic at **300 requests/minute** per IP by default.
2. **`CSRFMiddleware`** — Validates double-submit tokens (`csrf_token` cookie vs. `X-CSRF-Token` header) on cookie-authenticated writes (`POST`, `PUT`, `PATCH`, `DELETE`).
3. **`AuthMiddleware`** — Validates the HS256 JWT signature and verifies active session state in MongoDB.

### Sign-In, Request & Refresh Workflow

```text
+-----------------------------------------------------------------------------------+
|                        1. REGISTER & SIGN-IN FLOW                                 |
+-----------------------------------------------------------------------------------+

  [Browser / Client]
         |
         |--- (1) POST /api/v1/auth/register (username, email, password)
         |         +---> [FastAPI] ---> Creates user in MongoDB (Argon2id hash)
         |<-- 201 Created (No cookies set yet)
         |
         |--- (2) POST /api/v1/auth/login (identifier, password, remember_me)
         |         +---> [FastAPI] ---> Saves session in MongoDB `sessions`
         |<-- 200 OK + Sets 3 Cookies:
         |         * access_token  (HttpOnly, 15 min JWT)
         |         * refresh_token (HttpOnly, 7d or 30d)
         |         * csrf_token    (Readable by JS, echoed in headers)

+-----------------------------------------------------------------------------------+
|                     2. PROTECTED REQUESTS & TOKEN REFRESH                         |
+-----------------------------------------------------------------------------------+

  [Browser / Client]
         |
         |--- (3) POST /api/v1/transactions (Cookies + X-CSRF-Token header)
         |         +---> [SlowAPI] -> [CSRF Check] -> [JWT + MongoDB Session]
         |<-- 201 Created (Transaction saved)
         |
         |--- (4) POST /api/v1/auth/refresh (refresh_token + X-CSRF-Token)
         |         +---> [FastAPI] ---> Rotates token hash in MongoDB
         |         |     (If old token replayed -> 401 REPLAY_DETECTED + Revoke!)
         |<-- 200 OK + Fresh rotated cookies
```

### Session Cookies Issued on Sign-In

| Cookie | JS Access | Path | Lifetime | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `access_token` | `HttpOnly` | `/` | `15 min` (`ACCESS_TOKEN_EXPIRE_MINUTES`) | HS256 JWT with `sub` (user ID) and `sid` (session ID) |
| `refresh_token` | `HttpOnly` | `/api/auth` | `7d` (`30d` if `remember_me: true`) | Rotated opaque token used to mint fresh access tokens |
| `csrf_token` | Readable | `/` | Matches `refresh_token` | Echoed in `X-CSRF-Token` header on cookie-based writes |

### Key Auth Rules

| Rule | Behavior |
| :--- | :--- |
| **Dual Prefixes** | `auth_router` is mounted at both `/api/auth` and `/api/v1/auth`. All other routes live under `/api/v1`. |
| **RBAC (`user` / `admin`)** | Role is stored on the MongoDB `users` document (`role`, default `"user"`). Public `/register` ignores any supplied `role`. Admin routes require `require_roles("admin")`, reading fresh DB state on every request (`401` if logged out, `403` if not `admin`). Promote an admin with `python backend/scripts/set_admin.py <email>`. |
| **Session Limits** | Login revokes any active session from the browser's existing cookie before creating a new one, and enforces `MAX_ACTIVE_SESSIONS_PER_USER` (default `3`, revoking oldest overflow sessions). Expired sessions are auto-deleted via the `sessions_expires_at_ttl` index (`expires_at` BSON Date). |
| **Bearer Option** | Sending `Authorization: Bearer <JWT>` without cookies authenticates directly and bypasses cookie-based CSRF checks. |
| **Lockout** | Repeated failed login attempts lock the account temporarily (`429 ACCOUNT_LOCKED` with a `Retry-After` header). |
| **Replay Guard** | Reusing a rotated refresh token on `/refresh` revokes the entire session immediately (`401 REPLAY_DETECTED`). |
| **Account Wipe** | `DELETE /api/auth/me` (or `POST /api/auth/delete-account`) deletes the user, sessions, transactions, budgets, goals, imports, import staging, RAG docs, password reset tokens, and Redis keys (blocked with `400 LAST_ADMIN` if deleting the last active admin). |

---

## 2. End-to-End Feature Workflows

### Workflow A: Transaction Ingestion

```text
  OPTION A: TWO-STAGE SAFE IMPORT (Preview before saving)
  =======================================================
  [CSV/XLSX/PDF] ---> POST /api/v1/imports/validate
                             |
                             v
                   [Returns import_token + Error/Duplicate Report]
                             |
                   (User reviews & confirms)
                             |
                             v
                      POST /api/v1/imports/commit ---> [Saved to MongoDB + ChromaDB]


  OPTION B: DIRECT ONE-STEP IMPORT
  ================================
  [CSV/XLSX/PDF] ---> POST /api/v1/imports ----------> [Validate + Save Immediately]
```

- **Two-Stage Import:** Submit a file to `/validate` to inspect row errors and duplicate fingerprints, then confirm via `/commit` using the returned `import_token`.
- **Direct Import:** Submit directly to `/api/v1/imports` for single-step atomic validation and MongoDB insertion.

### Workflow B: Document RAG Q&A & Redis Caching

```text
  STEP 1: DOCUMENT INDEXING
  =========================
  [PDF/DOCX/TXT/CSV/XLSX <= 10MB]
         |
         v
  POST /api/v1/ai/rag/documents
         |---> Extract text & split into chunks (1000 chars / 150 overlap)
         |---> Embed via Gemini (gemini-embedding-001, 768-dim)
         +---> Save vectors to ChromaDB (tagged with user_id)


  STEP 2: ASKING QUESTIONS (WITH REDIS CACHE)
  ===========================================
  [User Question] ---> POST /api/v1/ai/rag/ask (history: [])
                             |
                             v
                    { Check Redis Cache }
                       /             \
               (HIT)  /               \  (MISS)
                     v                 v
        [Return Cached JSON]     [Search ChromaDB Top-K]
          ("cached": true)              |
                                        v
                                 [Gemini 3.5 Flash-Lite]
                                        |
                                        v
                                 [Save to Redis (1 hr TTL)]
                                        |
                                        v
                                 [Return Fresh JSON]
                                   ("cached": false)
```

---

## 3. Endpoint Reference

> **Legend:** `*` = Required | `?` = Optional | **Login** = Active session required | **+ CSRF** = Requires `X-CSRF-Token` header with cookies.

### 3.1 Health

| Method | Path | Auth | Request | Response & Errors |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/health` | Public | None | `200` `HealthResponse` (`status`) · `429` |
| `GET` | `/api/v1/health` | Public | None | `200` `HealthResponse` (`status`) · `429` |

### 3.2 Authentication

*(Available under both `/api/auth` and `/api/v1/auth`.)*

| Method | Path | Auth | Request | Response & Errors |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/register` | Public | `username*`, `email*`, `password*`, `confirm_password*` | `201` User JSON (no cookies) · `409`, `422` |
| `GET` | `/register/check-availability` | Login | Query: `username?`, `email?` | `200` Availability JSON · `401`, `422` |
| `POST` | `/login` | Public | `identifier*`, `password*`, `remember_me?` | `200` User JSON + 3 cookies · `401`, `422`, `429` |
| `POST` | `/refresh` | Refresh (+ CSRF) | `refresh_token` cookie or `X-Refresh-Token` header | `200` Rotated cookies · `401`, `403` |
| `GET` | `/logout` | Public | None | `303` Redirect to `/` (cookies cleared) · `429` |
| `POST` | `/logout` | Public (+ CSRF) | Empty body | `303` Redirect to `/` (cookies cleared) · `403`, `429` |
| `POST` | `/reset-password` | Public | `identifier*`, `new_password*`, `confirm_password*` | `200` Reset JSON · `404`, `422`, `500` |
| `POST` | `/forgot-password` | Public | Same as `/reset-password` | `200` Reset JSON (alias) · `404`, `422`, `500` |
| `GET` | `/me` | Login | None | `200` `UserMeResponse` · `401` |
| `DELETE` | `/me` | Login + CSRF | None | `200` Deletion summary · `401`, `403` |
| `POST` | `/delete-account` | Login + CSRF | None | `200` Deletion summary (alias) · `401`, `403` |

### 3.3 Transactions

| Method | Path | Auth | Request | Response & Errors |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/transactions` | Login + CSRF | `amount*`, `transaction_type*`, `category*`, `description?`, `date?`, `auto_filled?` | `201` `TransactionResponse` · `401`, `403`, `409`, `422` |
| `GET` | `/api/v1/transactions` | Login | Query: `transaction_type?`, `category?`, `start_date?`, `end_date?`, `search?`, `limit?`, `skip?` | `200` `TransactionListResponse` · `401`, `422` |
| `GET` | `/api/v1/transactions/budget-limit` | Login | Query: `transaction_type?`, `category?`, `date?`, `exclude_id?` | `200` `BudgetLimitResponse` · `401`, `422` |
| `GET` | `/api/v1/transactions/{transaction_id}` | Login | Path: `transaction_id*` | `200` `TransactionResponse` · `401`, `404`, `422` |
| `PATCH` | `/api/v1/transactions/{transaction_id}` | Login + CSRF | Path: `transaction_id*` \| Partial `TransactionUpdate` | `200` `TransactionResponse` · `401`, `403`, `404`, `422` |
| `PUT` | `/api/v1/transactions/{transaction_id}` | Login + CSRF | Path: `transaction_id*` \| Full `TransactionCreate` | `200` `TransactionResponse` · `401`, `403`, `404`, `422` |
| `DELETE` | `/api/v1/transactions/{transaction_id}` | Login + CSRF | Path: `transaction_id*` | `200` `MessageResponse` · `401`, `403`, `404`, `422` |

### 3.4 Budgets

| Method | Path | Auth | Request | Response & Errors |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/budgets` | Login + CSRF | `amount*`, `start_date*`, `name?`, `category?`, `transaction_type?`, `end_date?` | `201` `BudgetResponse` · `401`, `403`, `422` |
| `GET` | `/api/v1/budgets` | Login | Query: `limit?`, `skip?`, `month?` | `200` `BudgetListResponse` · `401`, `422` |
| `GET` | `/api/v1/budgets/{budget_id}` | Login | Path: `budget_id*` | `200` `BudgetResponse` · `401`, `404`, `422` |
| `PATCH` | `/api/v1/budgets/{budget_id}` | Login + CSRF | Path: `budget_id*` \| `BudgetUpdate` | `200` `BudgetResponse` · `401`, `403`, `404`, `422` |
| `DELETE` | `/api/v1/budgets/{budget_id}` | Login + CSRF | Path: `budget_id*` | `200` `MessageResponse` · `401`, `403`, `404`, `422` |
| `GET` | `/api/v1/budgets/{budget_id}/progress` | Login | Path: `budget_id*` | `200` `BudgetProgress` · `401`, `404`, `422` |

### 3.5 Financial Goals

| Method | Path | Auth | Request | Response & Errors |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/financial-goals` | Login + CSRF | `name*`, `target_amount*`, `description?`, `current_amount?`, `target_date?` | `201` `FinancialGoalResponse` · `401`, `403`, `422` |
| `GET` | `/api/v1/financial-goals` | Login | Query: `status?`, `min_date?`, `limit?`, `skip?` | `200` `FinancialGoalListResponse` · `401`, `422` |
| `GET` | `/api/v1/financial-goals/{goal_id}` | Login | Path: `goal_id*` | `200` `FinancialGoalResponse` · `401`, `404`, `422` |
| `PATCH` | `/api/v1/financial-goals/{goal_id}` | Login + CSRF | Path: `goal_id*` \| `FinancialGoalUpdate` | `200` `FinancialGoalResponse` · `401`, `403`, `404`, `422` |
| `DELETE` | `/api/v1/financial-goals/{goal_id}` | Login + CSRF | Path: `goal_id*` | `200` `MessageResponse` · `401`, `403`, `404`, `422` |
| `GET` | `/api/v1/financial-goals/{goal_id}/progress` | Login | Path: `goal_id*` | `200` `FinancialGoalProgress` · `401`, `404`, `422` |

### 3.6 Dashboard, Analytics, Imports & Reports

| Method | Path | Auth | Request | Response & Errors |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/dashboard` | Login | Query: `month*` (`YYYY-MM`) | `200` `DashboardResponse` · `401`, `422` |
| `GET` | `/api/v1/analytics/summary` | Login | Query: `month*` (`YYYY-MM`) | `200` `MonthlyAnalyticsSummary` · `401`, `422` |
| `POST` | `/api/v1/imports/validate` | Login + CSRF | Form: `file*`, `allow_partial?` | `200` `ImportResponse` (`import_token`, `errors`) · `400–422` |
| `POST` | `/api/v1/imports/commit` | Login + CSRF | Query: `success_status_code?` \| Body: `import_token*`, `duplicate_strategy?`, `partial_ok?` | `200` `ImportResponse` · `400–422` |
| `POST` | `/api/v1/imports` | Login + CSRF | Form: `file*`, `allow_partial?`, `duplicate_action?` | `201` Direct import JSON · `400–422` |
| `GET` | `/api/v1/reports/transactions` | Login | Query: `period?` (`month`\|`year`), `value*`, `format?` (`csv`, `xlsx`, `pdf`, `docx`, `txt`) | `200` Attachment download · `401`, `422` |

### 3.7 AI Insights & Document RAG

| Method | Path | Auth | Request | Response & Errors |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/ai/chat` | Login + CSRF | `message*`, `month?`, `include_recommendations?` | `200` `ChatResponse` · `401`, `403`, `422`, `502`, `503` |
| `POST` | `/api/v1/ai/spending-insights` | Login + CSRF | `question*`, `start_date?`, `end_date?`, `include_recommendations?` | `200` `SpendingInsightResponse` · `401`, `403`, `422`, `502`, `503` |
| `POST` | `/api/v1/ai/extract-transaction` | Login + CSRF | `text*` | `200` `TransactionExtractionResponse` · `401`, `403`, `422`, `502`, `503` |
| `GET` | `/api/v1/ai/rag/documents` | Login | None | `200` `list[RAGDocumentSummary]` · `401` |
| `POST` | `/api/v1/ai/rag/documents` | Login + CSRF | Form: `file*` (`.pdf`, `.docx`, `.txt`, `.csv`, `.xlsx`, `<= 10 MB`) | `201` `DocumentIndexResponse` · `400–422`, `502`, `503` |
| `DELETE` | `/api/v1/ai/rag/documents/{doc_id}` | Login + CSRF | Path: `doc_id*` | `204` No Content · `400–404`, `502`, `503` |
| `POST` | `/api/v1/ai/rag/ask` | Login + CSRF | `question*`, `k?` (`1–10`), `history?`, `source_type?`, `start_date?`, `end_date?` | `200` `RAGAnswerResponse` (`cached`) · `400–422`, `502`, `503` |

### 3.8 Admin (Requires `role: "admin"`)

*(All admin endpoints return `401` if unauthenticated and `403 FORBIDDEN` for non-admin users. Admins never see other users' transactions, budgets, or goals.)*

| Method | Path | Auth | Request | Response & Errors |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/admin/stats` | Admin | None | `200` Aggregate user, session, transaction, budget, goal, import, RAG doc counts & Redis cache status · `401`, `403` |
| `POST` | `/api/v1/admin/cache/clear` | Admin + CSRF | None | `200` Clears `rag:*`, `rag_sem:*`, `ver:*` Redis keys · `401`, `403` |
| `GET` | `/api/v1/admin/users` | Admin | Query: `search?`, `role?`, `is_active?`, `skip?`, `limit?` | `200` `AdminUserListResponse` (metadata + active session count, no `password_hash`) · `401`, `403` |
| `PATCH` | `/api/v1/admin/users/{user_id}/role` | Admin + CSRF | `role*` (`"user"` \| `"admin"`) | `200` Updated user (blocks self-demotion & last active admin) · `400`, `401`, `403`, `404` |
| `PATCH` | `/api/v1/admin/users/{user_id}/status` | Admin + CSRF | `is_active*` (`bool`) | `200` Updated user; deactivation revokes all sessions (blocks self & last active admin) · `400`, `401`, `403`, `404` |
| `POST` | `/api/v1/admin/users/{user_id}/logout` | Admin + CSRF | None | `200` Revokes all active sessions for the user · `401`, `403`, `404` |

---

## 4. Quickstart `curl` Workflows

Run in **Windows Git Bash**, **macOS**, or **Linux** while Uvicorn is running at `http://127.0.0.1:8000`.

### Step 1: Register, Sign In & Extract CSRF Token

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"username":"<YOUR_USERNAME>","email":"<YOUR_EMAIL>","password":"<YOUR_PASSWORD>","confirm_password":"<YOUR_PASSWORD>"}'

curl -s -c cookies.txt -X POST http://127.0.0.1:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"identifier":"<YOUR_USERNAME>","password":"<YOUR_PASSWORD>","remember_me":false}'

CSRF=$(awk '$6=="csrf_token"{print $7}' cookies.txt)
```

### Step 2: Create a Transaction & Check Monthly Dashboard

```bash
curl -s -b cookies.txt -X POST http://127.0.0.1:8000/api/v1/transactions \
  -H "Content-Type: application/json" \
  -H "X-CSRF-Token: $CSRF" \
  -d '{"amount":450.50,"transaction_type":"expense","category":"groceries","description":"Weekly market","date":"2026-11-15"}'

curl -s -b cookies.txt "http://127.0.0.1:8000/api/v1/dashboard?month=2026-11"
```

### Step 3: Bulk-Import Transactions

```bash
curl -s -b cookies.txt -X POST http://127.0.0.1:8000/api/v1/imports \
  -H "X-CSRF-Token: $CSRF" \
  -F "file=@data/transactions_sample.csv" \
  -F "duplicate_action=skip"
```

### Step 4: Upload a RAG Document & Ask a Question

```bash
curl -s -b cookies.txt -X POST http://127.0.0.1:8000/api/v1/ai/rag/documents \
  -H "X-CSRF-Token: $CSRF" \
  -F "file=@data/budget-guide.txt"

curl -s -b cookies.txt -X POST http://127.0.0.1:8000/api/v1/ai/rag/ask \
  -H "Content-Type: application/json" \
  -H "X-CSRF-Token: $CSRF" \
  -d '{"question":"What are the budgeting guidelines for groceries?","k":6,"history":[]}'
```

---

## 5. Error Responses & Status Codes

- **Authentication errors** return `{"success": false, "error": {"code": "...", "message": "...", "field": "..."}}`.
- **Domain & AI errors** return `{"detail": "..."}` (or `{"detail": ..., "errors": {...}}` on `422`).
- **Import errors** return an `ImportResponse` object with row-level `errors`, `grouped_errors`, and `duplicates`.

| Status | Error Code / Shape | Common Cause |
| :--- | :--- | :--- |
| `400` | `BAD_REQUEST` / `detail` | Empty filename, empty question/document, or malformed import request |
| `401` | `UNAUTHORIZED`, `INVALID_TOKEN`, `SESSION_*`, `REPLAY_DETECTED` | Missing, invalid, expired, revoked, or replayed token/session, or bad login credentials |
| `403` | `CSRF_ERROR` | Cookie-authenticated write request missing a matching `X-CSRF-Token` header |
| `404` | `USER_NOT_FOUND` / `detail` | Target user, transaction, budget, goal, or RAG `doc_id` does not exist |
| `409` | `DUPLICATE_EMAIL`, `DUPLICATE_USERNAME`, conflict | Account already registered, or duplicate transaction/import file detected |
| `413` | `detail` | Uploaded RAG document exceeds the `10 MB` (`MAX_DOCUMENT_SIZE`) limit |
| `415` | `detail` | Unsupported file extension uploaded to `POST /api/v1/ai/rag/documents` |
| `422` | `VALIDATION_ERROR`, `MAX_ROWS_EXCEEDED`, `MISSING_COLUMNS` | Schema check failure, image-only scanned PDF (`ScannedPdfError`), or invalid import rows |
| `429` | `ACCOUNT_LOCKED` or rate limit | Account temporarily locked after repeated wrong passwords, or IP exceeded `300 req/min` |
| `500` | `UPDATE_FAILED` | Unexpected database error while updating a password |
| `502` | `detail` | Upstream ChromaDB or Gemini API error during indexing, deletion, or Q&A |
| `503` | `detail` (+ `Retry-After` header) | Gemini API key missing (`LLMNotConfiguredError`), or all pooled keys exhausted (`AllKeysExhausted`) |