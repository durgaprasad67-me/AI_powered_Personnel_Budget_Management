# FinSight AI

A personal finance web app I built for tracking money across accounts, watching monthly budgets and savings goals, importing bank or spreadsheet records, and asking questions about your spending or uploaded documents.

<p align="center">
  <img src="docs/images/04-dashboard.png" alt="FinSight AI monthly dashboard" width="900">
</p>

## Contents

- [What it does](#what-it-does)
- [How it fits together](#how-it-fits-together)
- [Project structure](#project-structure)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [Redis caching (what was implemented)](#redis-caching-what-was-implemented)
- [Documentation](#documentation)
- [Author](#author)

## What it does

- **Landing page (`/`):** Responsive home page (`frontend/html/index.html`, styled by `frontend/static/css/index.css` with interactions in `frontend/static/js/index.js`) featuring product overview, features, 4-step workflow, target user groups, mission & values, FAQ accordion, email support, and direct Sign In navigation (`/login`).
- Tracks eight transaction types across cash inflows, expenses, investments, and loans, with search and date filters.
- Lets you set category or overall outflow budgets with alerts as spending passes thresholds, alongside long-term savings goals.
- Imports transactions from CSV, Excel, PDF, DOCX, and TXT files with duplicate detection, and exports monthly or yearly reports.
- Answers natural-language spending questions on `/insights` (`mode: "insights"`) and document-grounded questions over uploaded files through the unified RAG API (`POST /api/v1/ai/rag/ask`).
- Enforces two-role access control (`user` and `admin`) backed by MongoDB `role`, with an admin console at `/admin` (aggregate system counts, user list, **Make admin / Remove admin**, enable/disable, force logout, and RAG cache clear with confirmation) while keeping every user's financial data private.
- Caps active sessions at `3` per user (`MAX_ACTIVE_SESSIONS_PER_USER`), revokes the previous browser session cookie on re-login, and deletes expired sessions automatically via a MongoDB TTL index.
- Caches single-turn RAG and Insights answers in Redis (local or Upstash `rediss://`) using a 2-tier exact + semantic cache, invalidates per user when financial data changes, and falls back cleanly if Redis is off or unavailable.

## How it fits together

<p align="center">
  <img src="docs/images/architecture.png" alt="Architecture: the browser calls a FastAPI backend through middleware for rate limiting, auth and CSRF. The backend uses MongoDB Atlas, ChromaDB, the Gemini API and an optional Redis cache." width="900">
</p>

The browser talks to the FastAPI backend over HTTP and REST. Every request passes through the middleware for rate limiting, auth, and CSRF before it reaches the API routes. The routes call services that read and write MongoDB Atlas, search document vectors in ChromaDB, ask Gemini for answers, and optionally cache RAG answers in Redis. The backend is packaged as a Docker image and checked by GitHub Actions. The full route list and the sign-in flow are in the [API reference](docs/API.md).

## Project structure

```text
FinSight AI/
├── .github/workflows/ci.yml      # Automated tests, Ruff, import-linter & Docker build
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/     # REST routes (auth, admin, transactions, budgets, goals, imports, rag, reports, dashboard, health)
│   │   ├── core/                 # Config, security (Argon2id/JWT), middleware (auth/CSRF/CSP), page routes & Redis RAG cache
│   │   ├── domain/               # Pure-Python financial & date rules (isolated from DB/HTTP/AI)
│   │   ├── schemas/              # Pydantic v2 request/response models
│   │   ├── services/             # Business logic, analytics, file importing/parsers & RAG pipeline
│   │   ├── repositories/         # User-scoped MongoDB queries & aggregations
│   │   ├── db/                   # AsyncMongoClient connection, collections & startup indexes
│   │   ├── integrations/         # Multi-key Gemini pool, LLM/embedding wrappers & ChromaDB vector store
│   │   └── main.py               # FastAPI entrypoint, middleware stack, static mounts & lifespan hooks
│   ├── scripts/                  # Seed, migration, reindexing & verification scripts
│   └── tests/                    # Unit, API, fixture, live Gemini & Redis audit test suites
├── frontend/
│   ├── html/                     # Public & workspace HTML pages
│   └── static/                   # CSS stylesheets, modular JS clients & image/icon assets
├── data/                         # Sample CSV, Excel, PDF, DOCX, TXT & JSON datasets
├── deployment/                   # Docker Compose setup (backend + internal Redis 7)
└── docs/                         # Architecture, API, setup, testing, deployment & user guides
```

## Tech stack

| Layer          | Technology                                    | Used for                                |
|----------------|-----------------------------------------------|-----------------------------------------|
| Language       | Python 3.11                                   | Backend runtime                         |
| Web framework  | FastAPI                                       | REST API                                |
| Server         | Uvicorn                                       | Runs the FastAPI app                    |
| Authentication | JWT                                           | Login tokens, signed with `JWT_SECRET`  |
| Database       | MongoDB Atlas (`pymongo`)                     | Stores user and finance data            |
| AI / LLM       | Google Gemini (`google-genai`) with LangChain | Spending questions and document answers |
| Vector store   | ChromaDB                                      | Retrieval over uploaded documents (RAG) |
| Cache          | Redis (Upstash / local, optional)             | 2-tier RAG cache (exact + semantic)     |
| Frontend       | Vanilla HTML, CSS, JavaScript                 | Browser interface                       |
| Containers     | Docker                                        | Packaging the backend                   |
## Quick start

### Before you start

You need:

- Python 3.11
- A MongoDB Atlas cluster
- At least one Gemini API key

Redis is optional. For Atlas, Gemini, Redis, and Windows Git Bash details, read [docs/SETUP.md](docs/SETUP.md).

### 1. Clone the repository

```bash
git clone https://github.com/durgaprasad67-me/AI_powered_Personnel_Budget_Management.git
cd "FinSight AI/backend"
```

### 2. Create a virtual environment, install dependencies, and create `.env`

Use the block for your shell.

#### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

#### Windows Git Bash

```bash
python -m venv .venv
source .venv/Scripts/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

#### macOS or Linux

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

### 3. Fill in `backend/.env`

Open `backend/.env` and set these values:

| Variable           | What to put there                        |
|--------------------|------------------------------------------|
| `MONGO_USER`       | Your MongoDB Atlas database username     |
| `MONGO_PASSWORD`   | The password for that user               |
| `MONGO_CLUSTER`    | Your Atlas cluster address               |
| `GEMINI_API_KEY_1` | Your Gemini API key                      |
| `JWT_SECRET`       | A random secret, 32 characters or longer |

To promote an existing user to `admin` (public signup always creates `role="user"`):

```powershell
python backend/scripts/set_admin.py <email>
```

If you want Redis caching enabled (for example with Upstash Redis), also set:

```env
REDIS_ENABLED=true
REDIS_URL=rediss://default:<REDIS_PASSWORD>@<UPSTASH_HOST>:6379
CACHE_TTL_SECONDS=3600
```
### 4. Start the server

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

This command is the same in every shell.

### 5. Open the app

Once Uvicorn prints `Uvicorn running on http://127.0.0.1:8000`, open:

- `http://127.0.0.1:8000/` for the FinSight AI landing page (automatically redirects to `/dashboard` when signed in)
- `http://127.0.0.1:8000/login` for the Sign In page (`/signup` for registration)
- `http://127.0.0.1:8000/docs` for Swagger UI (available when `ENV=dev`)
- `http://127.0.0.1:8000/redoc` for ReDoc API reference (available when `ENV=dev`)

## Redis caching (what was implemented)

FinSight AI uses an optional, fail-open **2-tier Redis cache** (`backend/app/core/rag_cache.py`) compatible with both **Upstash Cloud Redis (`rediss://`)** and local Redis:

- **Tier 1 (Exact match):** Normalizes question spacing/punctuation and looks up `rag:{user_id}:v{ver}:{YYYY-MM-DD}:{hash}` before calling the LLM.
- **Tier 2 (Semantic match):** On a Tier-1 miss, embeds the question with Gemini (`SEMANTIC_SIMILARITY`) and checks `rag_sem:{user_id}:v{ver}:{YYYY-MM-DD}:{scope_digest}` (`cosine >= 0.95`) with strict guardrails so numbers, currencies, months/timeframes, and polarities (`first`/`last`, `income`/`expense`, `most`/`least`) must match. Rephrased hits reuse the single stored answer without duplicating `rag:` entries.
- **Per-user invalidation & deletion:** Creating, updating, importing, or deleting transactions, budgets, goals, or documents calls `invalidate_user_cache()` (`INCR ver:{user_id}`) so stale answers are bypassed immediately; account deletion calls `delete_user_cache()` to wipe all user keys.
- **Resilience:** Startup/shutdown lifecycle in `backend/app/main.py`, per-question single-flight locking in `POST /api/v1/ai/rag/ask`, TLS timeout tuning (`3s` for `rediss://`), and a `15s` fail-open circuit breaker ensure the app keeps working normally even if Redis goes down.

## Documentation

- [Frontend overview](frontend/README.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Data & AI pipeline](docs/DATA-AND-AI.md)
- [Setup and tests](docs/SETUP.md)
- [Testing guide](docs/TESTING.md)
- [How it works](docs/HOW-IT-WORKS.md)
- [API reference](docs/API.md)
- [Deployment and CI](docs/DEPLOYMENT.md)
- [User guide](docs/USER-GUIDE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)



## Author

**T. Durga Prasad**

GitHub: [durgaprasad67-me](https://github.com/durgaprasad67-me)
