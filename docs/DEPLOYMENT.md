# FinSight AI — Docker, Deployment & CI/CD

This guide covers containerizing FinSight AI with **Docker Compose**, configuring production environment variables, securing the internal **Redis** cache, and understanding the **GitHub Actions** CI pipeline.

---

## Contents

1. [Container Stack & Startup Workflow](#1-container-stack--startup-workflow)
2. [Build & Run with Docker / Docker Compose](#2-build--run-with-docker--docker-compose)
3. [Production Environment Variables](#3-production-environment-variables)
4. [Redis Security & Internal Networking](#4-redis-security--internal-networking)
5. [Health Checks](#5-health-checks)
6. [GitHub Actions CI Pipeline](#6-github-actions-ci-pipeline)
7. [Deploying, Rolling Back & Viewing Logs](#7-deploying-rolling-back--viewing-logs)

---

## 1. Container Stack & Startup Workflow

[deployment/docker-compose.yml](../deployment/docker-compose.yml) orchestrates two isolated services (`backend` and `redis`) backed by two persistent named volumes (`chroma_data` and `redis_data`).

```text
+-----------------------------------------------------------------------------------+
|                        DOCKER COMPOSE STARTUP & NETWORK FLOW                      |
+-----------------------------------------------------------------------------------+

  [Host / Reverse Proxy]
         |
         |--- Port 8000 (Published)
         v
  +-------------------------------------+       Internal Bridge Network       +-----------------------------+
  |          backend Container          | ----------------------------------> |       redis Container       |
  |  * Python 3.11-slim + Uvicorn       |    redis://:***@redis:6379/0        |  * redis:7-alpine           |
  |  * FastAPI REST API on 0.0.0.0:8000 |    (Waits for service_healthy)      |  * --requirepass enabled    |
  |  * Volume: chroma_data:/data/chroma |                                     |  * Port 6379 NOT published  |
  +-------------------------------------+                                     |  * Volume: redis_data       |
         |                                                                    +-----------------------------+
         +---> External HTTPS: MongoDB Atlas & Google Gemini API
```

---

## 2. Build & Run with Docker / Docker Compose

### Option A — Full Stack (`backend` + `redis:7-alpine`) via Docker Compose

1. Create `backend/.env` from `backend/.env.example` (never commit `backend/.env` to version control).
2. Set a strong `REDIS_PASSWORD` in `backend/.env` so Docker Compose substitutes `${REDIS_PASSWORD}` in both the Redis server command and the backend `REDIS_URL`.
3. Launch the stack from the repository root (works identically in **Windows PowerShell**, **Git Bash**, **macOS**, and **Linux**):

```bash
docker compose --env-file backend/.env -f deployment/docker-compose.yml up -d --build
docker compose --env-file backend/.env -f deployment/docker-compose.yml ps
```

**Startup sequence:**
1. Docker builds `backend` from [backend/Dockerfile](../backend/Dockerfile) (`python:3.11-slim`, installs `backend/requirements.txt`, and copies `app/`).
2. `redis` (`redis:7-alpine`) starts and runs its healthcheck (`redis-cli -a "$REDIS_PASSWORD" ping`) until it reports `healthy`.
3. `backend` starts (`condition: service_healthy`) on port `8000` with ChromaDB persisted in `chroma_data:/data/chroma`.

### Option B — Backend-Only Image Build

```bash
docker build -t finsight-backend backend
```

> **Static Frontend Note:** [backend/Dockerfile](../backend/Dockerfile) uses `backend/` as its build context and copies `app/`. The top-level `frontend/` directory (`frontend/html/`, `frontend/static/`) is not bundled inside the backend image—serve `frontend/` via Nginx/CDN in production or extend the Docker build context if serving HTML directly from the container.

---

## 3. Production Environment Variables

Configure these overrides in `backend/.env` (or your host secret manager) before deploying to production:

| Variable | Dev Value | Production Setting | Purpose & Impact |
| :--- | :--- | :--- | :--- |
| `ENV` | `dev` | `prod` | Disables `/docs`, `/redoc`, and `/openapi.json` (`docs_url=None`) and enforces `Secure` cookies |
| `COOKIE_SECURE` | `false` | `true` | Ensures `access_token`, `refresh_token`, and `csrf_token` cookies transmit only over HTTPS |
| `JWT_SECRET` | Random `>=32` chars | Unique `>=32`-char secret (`secrets.token_urlsafe(48)`) | Startup fails fast if missing, `< 32` chars, or matching a placeholder |
| `ALLOWED_ORIGINS` | `http://localhost:8000,...` | Exact HTTPS origin(s), e.g. `https://app.example.com` | Enforced by `CORSMiddleware` with `allow_credentials=True` |
| `TRUSTED_HOSTS` | `localhost,127.0.0.1,...` | JSON list of allowed `Host` headers, e.g. `["app.example.com"]` | Enforced by `TrustedHostMiddleware` |
| `MONGO_USER`, `MONGO_PASSWORD`, `MONGO_CLUSTER`, `DATABASE_NAME` | Atlas dev values | Dedicated least-privilege Atlas production credentials | Ensure your server/NAT egress IP is allowlisted in MongoDB Atlas |
| `GEMINI_API_KEYS` (or `GEMINI_API_KEY_1..3`) | Single key or pool | Comma-separated production keys | `GeminiKeyPool` rotates keys automatically on quota exhaustion |
| `REDIS_ENABLED` | `false` | `true` (when running via `docker-compose.yml`) | Compose injects `REDIS_URL=redis://:${REDIS_PASSWORD}@redis:6379/0` |
| `REDIS_PASSWORD` | `<YOUR_REDIS_PASSWORD>` | Strong generated password | Passed to `--requirepass` on `redis:7-alpine` |
| `CACHE_TTL_SECONDS` | `3600` | `3600` (or tuned TTL) | Expiration window (`EX`) for cached `rag:*` answers |
| `CHROMA_PERSIST_DIRECTORY` | `backend/chroma_db` | `/data/chroma` (named volume `chroma_data`) | Persists ChromaDB vector indexes across container rebuilds |

---

## 4. Redis Security & Internal Networking

[deployment/docker-compose.yml](../deployment/docker-compose.yml) hardens Redis by default:

1. **Password & Memory Cap:** Redis starts with `--bind 0.0.0.0 --protected-mode yes --requirepass ${REDIS_PASSWORD} --maxmemory 128mb --maxmemory-policy allkeys-lru`. Unauthenticated commands are rejected (`NOAUTH`), and `allkeys-lru` prevents unbounded memory growth.
2. **Internal-Only Port `6379`:** The `redis` service intentionally omits a `ports:` mapping so port `6379` is never exposed on the host's public network interface. Only containers on the internal Compose bridge network (`backend`) can reach `redis:6379`. If you ever need temporary local debugging, bind only to loopback (`"127.0.0.1:6379:6379"`) in a local override file.

---

## 5. Health Checks

| Target | Check Mechanism | Schedule & Behavior |
| :--- | :--- | :--- |
| **`redis` container** | `redis-cli -a "$REDIS_PASSWORD" ping \| grep -q PONG` | Runs every `10s` (`3s` timeout, `5` retries); `backend` waits for `service_healthy` |
| **`backend` API** | `GET /health` & `GET /api/v1/health` → `200 {"status": "ok"}` | Lightweight liveness check ([health.py](../backend/app/api/v1/endpoints/health.py)); MongoDB ping, index creation, and Redis init execute during FastAPI startup |

Verify backend liveness once running:

```bash
curl -fsS http://127.0.0.1:8000/health
```

---

## 6. GitHub Actions CI Pipeline

[.github/workflows/ci.yml](../.github/workflows/ci.yml) (`Backend checks`) runs automatically on every `push` and `pull_request` on `ubuntu-latest`:

```text
  [Push / Pull Request]
         |
         +---> (1) Setup Python 3.11 & install backend/requirements-dev.txt
         +---> (2) Bytecode check (python -m compileall backend/app)
         +---> (3) Unit & API tests (pytest tests -v, offline fakes, skips @pytest.mark.live)
         +---> (4) Import smoke test (python -c "import app.main")
         +---> (5) Code hygiene & dead-code audit (scripts/check_code_hygiene.py)
         +---> (6) Ruff lint & format check (ruff check --select F,I,TID252 . && ruff format --check .)
         +---> (7) Architecture layer contracts (lint-imports + grep import guards)
         +---> (8) Container build verification (docker build -t finsight-backend backend)
```

### Repository Secrets

- **Current CI Workflow:** Requires **zero** GitHub Repository Secrets—`ci.yml` injects a synthetic test-only `JWT_SECRET` and executes offline tests with in-memory fakes.
- **Future CD Extensions:** If you add an automated deployment or live Gemini test job later, store SSH keys, registry credentials, and production API keys in **GitHub Repository Secrets**.

---

## 7. Deploying, Rolling Back & Viewing Logs

### Deploy or Update

```bash
git fetch origin
git checkout <TARGET_TAG_OR_COMMIT>
docker compose --env-file backend/.env -f deployment/docker-compose.yml up -d --build
docker compose --env-file backend/.env -f deployment/docker-compose.yml ps
curl -fsS http://127.0.0.1:8000/health
```

### Roll Back to a Previous Release

Check out the previous known-good commit or tag and recreate the `backend` container while preserving the `chroma_data` and `redis_data` volumes:

```bash
git checkout <PREVIOUS_GOOD_TAG_OR_COMMIT>
docker compose --env-file backend/.env -f deployment/docker-compose.yml up -d --build backend
```

If an embedding model or index change occurred during a failed upgrade, rebuild vectors inside the restored container:

```bash
docker compose -f deployment/docker-compose.yml exec backend python scripts/reindex_vectors.py --rebuild
```

### View Container Logs

```bash
# Follow both backend and redis logs in real time
docker compose -f deployment/docker-compose.yml logs -f backend redis

# View the last 200 lines of backend logs
docker compose -f deployment/docker-compose.yml logs --tail 200 backend
```