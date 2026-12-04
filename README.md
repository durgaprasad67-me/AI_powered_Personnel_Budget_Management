# FinSight AI

A personal finance web app I built for tracking money across accounts, watching monthly budgets and savings goals, importing bank or spreadsheet records, and asking questions about your spending or uploaded documents.

<p align="center">
  <img src="docs/images/04-dashboard.png" alt="FinSight AI monthly dashboard" width="900">
</p>

## Contents

- [What it does](#what-it-does)
- [How it fits together](#how-it-fits-together)
- [Tech stack](#tech-stack)
- [Quick start](#quick-start)
- [Documentation](#documentation)
- [What is not finished yet](#what-is-not-finished-yet)
- [Author](#author)

## What it does

- Tracks eight transaction types across cash inflows, expenses, investments, and loans, with search and date filters.
- Lets you set category or overall outflow budgets with alerts as spending passes thresholds, alongside long-term savings goals.
- Imports transactions from CSV, Excel, PDF, DOCX, and TXT files with duplicate detection, and exports monthly or yearly reports.
- Answers natural-language spending questions on `/insights` and document-grounded questions over uploaded files through the RAG API.
- Caches single-turn RAG answers in Redis when enabled, and falls back cleanly without failing if Redis is off or down.

## How it fits together

<p align="center">
  <img src="docs/images/architecture.png" alt="Architecture: the browser calls a FastAPI backend through middleware for rate limiting, auth and CSRF. The backend uses MongoDB Atlas, ChromaDB, the Gemini API and an optional Redis cache." width="900">
</p>

The browser talks to the FastAPI backend over HTTP and REST. Every request passes through the middleware for rate limiting, auth, and CSRF before it reaches the API routes. The routes call services that read and write MongoDB Atlas, search document vectors in ChromaDB, ask Gemini for answers, and optionally cache RAG answers in Redis. The backend is packaged as a Docker image and checked by GitHub Actions. The full route list and the sign-in flow are in the [API reference](docs/API.md).

## Tech stack
 ----------------------------------------------------------------------------------------------------------
| Layer          | Technology                                    | Used for                                |
|----------------|-----------------------------------------------|-----------------------------------------|
| Language       | Python 3.11                                   | Backend runtime                         |
| Web framework  | FastAPI                                       | REST API                                |
| Server         | Uvicorn                                       | Runs the FastAPI app                    |
| Authentication | JWT                                           | Login tokens, signed with `JWT_SECRET`  |
| Database       | MongoDB Atlas (`pymongo`)                     | Stores user and finance data            |
| AI / LLM       | Google Gemini (`google-genai`) with LangChain | Spending questions and document answers |
| Vector store   | ChromaDB                                      | Retrieval over uploaded documents (RAG) |
| Cache          | Redis (optional)                              | Caches single-turn RAG answers          |
| Frontend       | Vanilla HTML, CSS, JavaScript                 | Browser interface                       |
| Containers     | Docker                                        | Packaging the backend                   |
------------------------------------------------------------------------------------------------------------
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
 ----------------------------------------------------------------
| Variable           | What to put there                        |
|--------------------|------------------------------------------|
| `MONGO_USER`       | Your MongoDB Atlas database username     |
| `MONGO_PASSWORD`   | The password for that user               |
| `MONGO_CLUSTER`    | Your Atlas cluster address               |
| `GEMINI_API_KEY_1` | Your Gemini API key                      |
| `JWT_SECRET`       | A random secret, 32 characters or longer |
----------------------------------------------------------------
### 4. Start the server

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

This command is the same in every shell.

### 5. Open the app

Once Uvicorn prints `Uvicorn running on http://127.0.0.1:8000`, open:

- `http://127.0.0.1:8000/` for the app
- `http://127.0.0.1:8000/docs` for Swagger UI (available when `ENV=dev`)

## Documentation

- [Setup and tests](docs/SETUP.md)
- [How it works](docs/HOW-IT-WORKS.md)
- [API reference](docs/API.md)
- [Deployment and CI](docs/DEPLOYMENT.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)

## What is not finished yet

- The RAG upload and Q&A endpoints (`/api/v1/ai/rag/*`) work through the API and `/docs`. There is no frontend upload or Q&A screen for them yet.
- `backend/Dockerfile` only copies `backend/app` and leaves out the `frontend/` folder.
- `pytest-cov` is not configured.
- One Ruff import-order warning and four Vulture dead-code warnings still fail the local hygiene script.
- There is no `LICENSE` file yet.

## Author

**T. Durga Prasad**

GitHub: [durgaprasad67-me](https://github.com/durgaprasad67-me)