# FinSight AI — Troubleshooting & Security

Use this guide to quickly diagnose startup, database, authentication, Gemini AI, Redis cache, and file import issues, and review FinSight AI's built-in security controls.

---

## Contents

1. [Quick Diagnostic Workflow](#1-quick-diagnostic-workflow)
2. [Startup & Database Issues](#2-startup--database-issues)
3. [Python & Virtual Environment Issues](#3-python--virtual-environment-issues)
4. [Authentication, Sessions, CSRF & CORS](#4-authentication-sessions-csrf--cors)
5. [Gemini AI, ChromaDB & RAG Q&A](#5-gemini-ai-chromadb--rag-qa)
6. [Redis Cache Issues](#6-redis-cache-issues)
7. [File Import & Report Issues](#7-file-import--report-issues)
8. [Security Controls & Hardening Checklist](#8-security-controls--hardening-checklist)

---

## 1. Quick Diagnostic Workflow

```text
+-----------------------------------------------------------------------------------+
|                        FAST ISSUE TRIAGE WORKFLOW                                 |
+-----------------------------------------------------------------------------------+

  [Encountered an Error?]
         |
         +---> Fails on Startup? ---------> Check backend/.env (MONGO_*, JWT_SECRET >= 32)
         |                                  & Atlas IP Network Access
         |
         +---> 401 / 403 / Redirect Loop? -> Check COOKIE_SECURE=false (for HTTP)
         |                                  & X-CSRF-Token header on cookie writes
         |
         +---> 502 / 503 on AI / RAG? ----> Check GEMINI_API_KEY_* in backend/.env
         |                                  or run scripts/reindex_vectors.py --rebuild
         |
         +---> 409 / 422 on Import? ------> Check 5 MB / 500-row limit & YYYY-MM-DD dates
```

---

## 2. Startup & Database Issues

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `RuntimeError: MONGO_USER, MONGO_PASSWORD and MONGO_CLUSTER must be set` | Missing MongoDB Atlas credentials in `backend/.env` | Copy `backend/.env.example` to `backend/.env` and fill in valid `MONGO_USER`, `MONGO_PASSWORD`, and `MONGO_CLUSTER` values |
| `ServerSelectionTimeoutError` on startup | Your IP is blocked in MongoDB Atlas Network Access, wrong cluster hostname, or no internet access | In MongoDB Atlas → **Network Access**, add your current IP (or `0.0.0.0/0` for local testing) and ensure `MONGO_CLUSTER` has no `mongodb+srv://` prefix or trailing `/` |
| `OperationFailure: bad auth : authentication failed` | Incorrect Atlas database username/password or insufficient permissions on `DATABASE_NAME` | Verify Database Access credentials in Atlas (special characters are URL-encoded automatically via `quote_plus()`) |
| `JWT_SECRET is missing or under 32 characters` or insecure placeholder error | Empty, short (`< 32` chars), or template `JWT_SECRET` in `backend/.env` | Generate a strong secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) and set `JWT_SECRET` in `backend/.env` |
| `Errno 10048` / `[Errno 98] Address already in use` on port `8000` | Another process or Uvicorn instance is already bound to `127.0.0.1:8000` | Stop the existing process or pass `--port 8001` to Uvicorn and add `http://127.0.0.1:8001` to `ALLOWED_ORIGINS` |
| `Invalid host header` (`400 Bad Request`) | Incoming `Host` header is not listed in `TRUSTED_HOSTS` | Add your hostname using JSON array syntax in `backend/.env` (e.g., `TRUSTED_HOSTS=["example.com","localhost"]`) |

---

## 3. Python & Virtual Environment Issues

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `Activate.ps1 cannot be loaded because running scripts is disabled on this system` | Default Windows PowerShell execution policy restricts `.ps1` scripts | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` or invoke `..\.venv\Scripts\python.exe` directly without activating |
| `Microsoft Visual C++ 14.0 or greater is required` during `pip install` | Installing dependencies on Python 3.12+ or 32-bit Python without prebuilt binary wheels | Use **64-bit Python 3.11** (`py -3.11 -m venv .venv`), or install Microsoft C++ Build Tools |

---

## 4. Authentication, Sessions, CSRF & CORS

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| Redirect loop to `/?next=%2Fdashboard` or `401 UNAUTHORIZED` right after sign-in | `COOKIE_SECURE=true` is set while browsing over plain `http://` (browser ignores `Secure` cookies) | Set `COOKIE_SECURE=false` and `ENV=dev` for local HTTP development; use HTTPS when `COOKIE_SECURE=true` or `ENV=prod` |
| `401 SESSION_EXPIRED`, `SESSION_REVOKED`, or `REPLAY_DETECTED` | Access token (`15m`) or refresh session expired, logged out, or an old refresh token was reused | Sign in again at `/` to establish a fresh session and rotated cookies |
| `403 CSRF_ERROR` (`Invalid or missing CSRF token`) | `POST`, `PUT`, `PATCH`, or `DELETE` request included cookies without a matching `X-CSRF-Token` header | Copy the `csrf_token` cookie value into `-H "X-CSRF-Token: <value>"`, or authenticate via `Authorization: Bearer <JWT>` without cookies |
| `429 ACCOUNT_LOCKED` (`Retry-After: 900`) | 5 consecutive failed sign-in attempts triggered temporary lockout | Wait `15` minutes before attempting to sign in again |
| Browser console CORS error on `fetch()` | Frontend origin is missing from `ALLOWED_ORIGINS` | Add the exact scheme, host, and port (e.g., `http://127.0.0.1:8000`) to `ALLOWED_ORIGINS` in `backend/.env` |
| `/docs` or `/redoc` returns `404` or renders blank | `ENV` is not set to `dev`, or `https://cdn.jsdelivr.net` is unreachable | Set `ENV=dev` in `backend/.env` and restart Uvicorn; ensure internet access to `cdn.jsdelivr.net` for Swagger UI and ReDoc assets |

---

## 5. Gemini AI, ChromaDB & RAG Q&A

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `503 {"detail":"AI service is not configured."}` (`LLMNotConfiguredError`) | No Gemini API key is configured in `GEMINI_API_KEYS`, `GEMINI_API_KEY_1..3`, or `GEMINI_API_KEY` | Add at least one valid Gemini API key in `backend/.env` and restart Uvicorn |
| `503 {"detail":"Gemini is temporarily unavailable. Please retry later."}` (`AllKeysExhausted`) | All pooled Gemini keys hit rate limits (`65s` cooldown) or daily quotas (`3600s` cooldown) | Wait for the `Retry-After` interval, verify keys in Google AI Studio, or configure multiple keys in `GEMINI_API_KEYS` |
| `RuntimeError: ... Expected ... dimensions` / rebuild hint | `CHROMA_PERSIST_DIRECTORY` contains vectors from a different embedding model or dimension | From `backend/`, run `python scripts/reindex_vectors.py --rebuild` to rebuild the vector collection cleanly |
| RAG returns `"I don't know based on the available FinSight data."` | No documents uploaded yet, similarity score below `RAG_MIN_SCORE` (`0.55`), or out-of-sync vectors | Upload reference files via `POST /api/v1/ai/rag/documents`, rephrase using terms from the document, or run `python scripts/reindex_vectors.py` |
| `422` when uploading a PDF (`ScannedPdfError`) | PDF contains scanned images with no selectable text layer | Convert the file to a text-searchable PDF using OCR externally, or upload `.txt` / `.docx` instead |

---

## 6. Redis Cache Issues

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| Startup warning: `Redis unavailable; continuing without Redis cache.` | `REDIS_ENABLED=true` while the Redis server/container is stopped or `REDIS_URL` is misconfigured | FinSight fails open automatically without downtime. Start Redis (`docker start finsight-redis`) or set `REDIS_ENABLED=false` in `backend/.env` |
| Repeated `/api/v1/ai/rag/ask` calls always return `"cached": false` | `REDIS_ENABLED=false`, `history` is non-empty, answer was a non-cacheable fallback, or a write invalidated `ver:{user_id}` | Enable Redis (`REDIS_ENABLED=true`), send standalone queries (`history: []`), and verify Redis with `docker exec finsight-redis redis-cli ping` |

---

## 7. File Import & Report Issues

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `FILE_TOO_LARGE` or `MAX_ROWS_EXCEEDED` on `/imports` | File exceeds `5 MB` or contains more than `500` rows | Split large spreadsheets into batches of `<= 500` rows under `5 MB` |
| `UNSUPPORTED_FORMAT` or `415 Unsupported Media Type` | `/imports` accepts `.csv,.xlsx,.xls,.pdf,.docx,.txt`; `/api/v1/ai/rag/documents` accepts `.pdf,.docx,.txt,.csv,.xlsx` (`<= 10 MB`) | Convert legacy `.xls` files to `.xlsx` or `.csv` before uploading to `/api/v1/ai/rag/documents` |
| `MISSING_COLUMNS`, `DUPLICATE_HEADER`, or `INVALID_DATE` | Missing required headers (`date`, `amount`, `category`, `type`), duplicate column names, or unrecognized date format | Download **sample_transactions_template.csv** in the validation modal and format dates as `YYYY-MM-DD`, `DD/MM/YYYY`, or `DD-MM-YYYY` |
| `409` duplicate file or duplicate records warning | File hash matches a prior upload, or rows match existing transaction fingerprints | Select **Import new records only (Recommended)** or **Import all (including duplicates)** in the confirmation prompt |

---

## 8. Security Controls & Hardening Checklist

| Layer | Security Control | Implementation Details |
| :--- | :--- | :--- |
| **Passwords & Lockout** | **Argon2id Hashing & Timing Guard** | Hashes passwords with Argon2id (`time_cost=3`, `memory_cost=65536`, `parallelism=4`), executes dummy hash verification on unknown users to prevent enumeration, and locks accounts for `15` minutes after `5` failed login attempts. |
| **Tokens & Sessions** | **HS256 JWT + Stateful Revocation** | Enforces a `>= 32`-character non-placeholder `JWT_SECRET` at startup. Access tokens (`15m`) are verified against active MongoDB `sessions`. Refresh tokens are stored as SHA-256 hashes, rotated on `/refresh`, and revoke the session on replay (`REPLAY_DETECTED`). |
| **Transport & Web** | **CSRF, Headers & Rate Limiting** | Double-submit `X-CSRF-Token` validation on cookie writes, `TrustedHostMiddleware`, explicit `CORSMiddleware` origins, `SlowAPIMiddleware` (`300/min`), `X-Frame-Options: DENY`, `nosniff`, CSP, and `Cache-Control: no-store` on HTML/auth responses. |
| **Data & AI Safety** | **Strict Isolation & Prompt Guards** | All MongoDB queries use `build_user_scope_filter(user_id)` and ChromaDB enforces `user_id` filtering fail-closed. RAG wraps retrieved chunks in untrusted-data delimiters to prevent prompt injection and blocks cross-user queries before LLM execution. |
| **Exports & Secrets** | **Formula Sanitization & Network Isolation** | CSV imports/exports sanitize Excel formula-injection prefixes (`CWE-1236`), Gemini API keys are masked in logs, `.env` is git-ignored, and Docker Compose keeps Redis internal-only (`6379` unexposed) with `--requirepass`. |