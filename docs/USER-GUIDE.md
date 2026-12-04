# FinSight AI — User Guide

Welcome to **FinSight AI**—a personal finance workspace for tracking transactions across accounts, managing monthly budgets and savings goals, importing bank records, and asking natural-language questions about your spending or uploaded documents.

---

## Contents

1. [Your FinSight AI Journey](#1-your-finsight-ai-journey)
2. [Account Sign-Up, Sign-In & Profile Controls](#2-account-sign-up-sign-in--profile-controls)
3. [Dashboard & Analytics](#3-dashboard--analytics)
4. [Transactions, Budgets & Financial Goals](#4-transactions-budgets--financial-goals)
5. [Importing Data & Exporting Reports](#5-importing-data--exporting-reports)
6. [AI Assistant & Document RAG Q&A](#6-ai-assistant--document-rag-qa)

---

## 1. Your FinSight AI Journey

```text
+-----------------------------------------------------------------------------------+
|                         END-TO-END USER WORKFLOW                                  |
+-----------------------------------------------------------------------------------+

  [1. Create Account]       [2. Record or Import]       [3. Set Guardrails]
  /signup  -->  /      ---> /transactions or /imports -> /budgets & /goals
  (Register & Sign In)      (8 types or bulk CSV/XLSX)  (50/75/100% alerts & targets)
                                                               |
                                                               v
  [5. Ask AI & Export]                                  [4. Track Cash Flow]
  /insights, RAG & /reports <-------------------------- /dashboard & /analytics
  (Spending Q&A & PDF/XLSX)                             (Monthly/yearly trends)
```

| Step | Screen | What You Accomplish |
| :--- | :--- | :--- |
| **1. Get Started** | `/signup` → `/` | Create an account, sign in (with optional 30-day **Remember me**), and monitor your live session timer. |
| **2. Build Your Ledger** | `/transactions` or `/imports` | Log entries across **8 transaction types** or bulk-import files (up to `5 MB` / `500` rows) with automatic duplicate detection. |
| **3. Control & Save** | `/budgets` & `/goals` | Set category or overall outflow budgets with threshold alerts and track long-term savings goals. |
| **4. Analyze Trends** | `/dashboard` & `/analytics` | Review cash inflows vs. outflows, category distributions, and month-over-month activity. |
| **5. Ask AI & Export** | `/insights`, `/reports`, RAG API | Ask spending questions, query uploaded documents (`<= 10 MB`), or export statements in 5 formats. |

---

## 2. Account Sign-Up, Sign-In & Profile Controls

### Sign Up (`/signup`)

Open `http://127.0.0.1:8000/signup` (alias `/register`) and enter a unique username, email address, and password. Once your account is created, FinSight AI directs you to the Sign-In page to start your first session.

![FinSight AI registration screen](images/02-register.png)

### Sign In (`/`) & Reset Password (`/forgot-password`)

Open `http://127.0.0.1:8000/` (aliases `/login`, `/signin`) and log in with either your **email** or **username**:

- **Remember me:** Keeps your session active for **30 days** (`REMEMBER_ME_DAYS`) instead of the standard **7 days** (`REFRESH_TOKEN_EXPIRE_DAYS`).
- **Forgot Password (`/forgot-password`):** Reset your account password using your username or email.
- **Automatic Redirects:** Visiting any protected screen while signed out redirects you to `/?next=<original_path>` and returns you there after sign-in.

![FinSight AI sign in screen](images/03-login.png)

### Profile Menu, Session Timer & Account Deletion

Click your **profile avatar** in the top-right header on any page to open the account menu:

- **Account Details:** Shows your **Username**, **Email**, **Member since** date, and **Last login** timestamp.
- **Session Timer:** Displays a live **Expires in** countdown for your current access session.
- **Log out:** Immediately revokes your active session and clears browser cookies.
- **Delete account:** Permanently erases your profile, sessions, transactions, budgets, goals, uploaded RAG documents, vector embeddings, and cached answers.

![FinSight AI profile dropdown showing session timer and delete account option](images/08-profile-or-settings.png)

### Notifications Drawer

Click the **bell icon** in the top-right header to view alerts—such as budget threshold warnings (at **50%**, **75%**, and **100%** utilization) and import summaries. Use **Select all**, **Delete selected**, or close (`×`) to manage your inbox.

---

## 3. Dashboard & Analytics

### Dashboard (`/dashboard` — Finance Overview)

Your home screen summarizes monthly performance and links directly to every workspace:

- **Interactive Charts:** Switch **Cash flow view mode**, **Chart time period**, and **Distribution view mode** to inspect income vs. outflow trends.
- **Quick-Jump Shortcuts:** Use **Explore ↗** (`/analytics`), **View all ↗** (`/transactions`), **All budgets ↗** (`/budgets`), and **View goals ↗** (`/goals`) to drill deeper.

| Desktop Dashboard (`1440×900`) | Mobile Dashboard (`390×844`) |
| :---: | :---: |
| ![FinSight AI monthly financial overview dashboard](images/04-dashboard.png) | ![FinSight AI responsive mobile dashboard](images/09-mobile-dashboard.png) |

### Analytics (`/analytics`)

Inspect detailed category and stream breakdowns for any period:

- **Month Navigation:** Step backward (`<`) or forward (`>`) by month, or pick any month directly.
- **Visual Breakdowns:** View **Cash Outflows by Category**, **Cash Inflows by Category**, **Cash Flow Stream Comparison**, and **All 8 Transaction Types Distribution**.
- **Dynamic Explorer:** Filter category tables by **All Types (8)**, **Cash Inflows**, or **Cash Outflows**.

---

## 4. Transactions, Budgets & Financial Goals

### Transactions Ledger (`/transactions`)

Search, filter, add, edit, or delete individual financial entries:

![FinSight AI transactions ledger with search, type, category, and period filters](images/05-logs-screen.png)

- **Search & Filter Toolbar:**
  - **Search:** Match by description text or amount.
  - **Type:** Filter across all **8 supported transaction types** (`income`, `expense`, `investment`, `investment_return`, `loan_taken`, `loan_repaid`, `loan_given`, `loan_collected`).
  - **Category & Period:** Filter by category and toggle between **Monthly** and **Yearly** views, or click **Clear filters** to reset everything.
- **Add or Edit (`+ Add transaction`):**
  - Enter **Date**, **Type**, **Amount** (minimum `0.01`), **Category** (preset or custom `2–30` characters), and optional **Description** (up to `200` characters).
  - Deleting a record asks for confirmation (**Yes, delete** / **No, keep it**).

### Budgets (`/budgets`)

Click **+ Create budget** to set spending guardrails:

- **Scope:** Apply the budget to **Expenses**, **Investments**, **Loan repayments**, **Loans given**, or **All cash outflows**.
- **Target & Dates:** Choose a **Category** (`2–30` characters), **Amount (₹)** (`0.01` to `100,000,000.00`), required **Start date**, and optional **End date**.
- **Automatic Threshold Alerts:** Whenever you log or import transactions, FinSight checks active budgets and notifies you as spending crosses **50%**, **75%**, and **100%**.

### Financial Goals (`/goals`)

Click **+ Add goal** to track savings or debt-payoff targets:

- Provide a **Goal name** (up to `100` characters), **Target amount** (`≥ 0.01`), optional **Current amount** (`≥ 0`), and **Target date**, then click **Save goal**. You can update progress or remove goals at any time.

---

## 5. Importing Data & Exporting Reports

### Import Data (`/imports`)

Bulk-upload bank statements or spreadsheets with built-in row validation and duplicate protection:

| Rule / Feature | Specification |
| :--- | :--- |
| **Supported Formats** | `.csv`, `.xlsx`, `.xls`, `.pdf`, `.docx`, `.txt` |
| **File & Row Limits** | Up to **5 MB** per file and **500 rows** per import (empty files are rejected) |
| **Accepted Date Formats** | `YYYY-MM-DD`, `DD/MM/YYYY`, or `DD-MM-YYYY` |
| **Error Handling** | Collects up to `100` row errors (`50` shown in preview), lets you download `finsight_import_error_report.csv` or `sample_transactions_template.csv`, and offers **Import valid rows only** for partial batches |
| **Duplicate Protection** | Flags matching transaction fingerprints and lets you choose **Import new records only (Recommended)** or **Import all (including duplicates)** |

Click **Upload and import** to process the selected file, or **Clear** to reset the upload box.

### Reports (`/reports`)

Generate, preview, and download statements for any month or year:

- **Period Selection:** Toggle between **Monthly** and **Yearly** to preview matching rows in the **Selected transactions** table.
- **Export Formats:** Click **Transaction report** to download in **CSV**, **Excel (`.xlsx`)**, **PDF**, **DOCX**, or **TXT**, or click **Print report** for a print-ready summary.

---

## 6. AI Assistant & Document RAG Q&A

FinSight AI offers two complementary AI capabilities:

1. **Ask FinSight AI (`/insights`):** Answers spending questions directly from your live aggregated financial totals.
2. **Document RAG Q&A (`/api/v1/ai/rag/documents` & `/api/v1/ai/rag/ask`):** Indexes uploaded financial documents and answers grounded questions via API clients or Swagger UI (`/docs` when `ENV=dev`).

| Ask FinSight AI (`/insights`) | Swagger OpenAPI Docs (`/docs`, `ENV=dev`) |
| :---: | :---: |
| ![FinSight AI spending insight answer](images/06-ai-assistant-answer.png) | ![FinSight AI FastAPI Swagger OpenAPI docs page](images/10-swagger-docs.png) |

### Using Ask FinSight AI (`/insights`)

1. Enter a question in the **Question** field (minimum `3` characters).
2. Keep **Include recommendations** checked to receive actionable budgeting tips alongside your summary.
3. Click **Get Insight** (or **Clear** to start over).

### Uploading Reference Documents (`POST /api/v1/ai/rag/documents`)

- **Allowed Formats:** `.pdf`, `.docx`, `.txt`, `.csv`, `.xlsx` *(Note: legacy `.xls` is supported on `/imports`, not for RAG knowledge uploads)*.
- **Size Limit:** Up to **10 MB** per document.
- **Text-Searchable PDFs Only:** PDFs must contain selectable text; image-only scanned PDFs are rejected because OCR is not performed.

### What the AI Can and Cannot Answer

| Can Answer | Cannot Answer |
| :--- | :--- |
| Spending totals, income vs. expenses, net cash flow, category breakdowns, budgets, and goals calculated from your records | Another user's or named individual's financial records (blocked immediately with `Access Denied`) |
| Specific facts, rules, or figures grounded in your uploaded documents (`.pdf`, `.docx`, `.txt`, `.csv`, `.xlsx`) with source citations | Facts absent from your records or uploaded files (replies *"I don't know based on the available FinSight data."*) |
| Filtered searches by source type (`document` or `transaction`), date window, chunk count (`k` `1–10`), and up to `8` conversation turns | Unverified guesses, external market prices, general trivia, or image-only scanned PDFs |

### Tips for Better AI Answers

- **Include a timeframe:** Ask *"How much did I spend on groceries in November 2026?"* instead of *"How much do I spend?"*.
- **Name categories or documents:** Ask *"What percentage does budget-guide.txt recommend for fixed needs?"*.
- **Use standalone questions for instant speed:** Leaving `history: []` on `/api/v1/ai/rag/ask` enables Redis caching for repeat queries.

### Understanding `"cached": true`

- When Redis caching is enabled (`REDIS_ENABLED=true`, default 1-hour TTL), standalone `/api/v1/ai/rag/ask` responses return `"cached": false` on the first run and `"cached": true` on subsequent identical questions (normalized for whitespace, case, Unicode, and decimal values).
- **Always Fresh:** Adding, editing, deleting, or importing transactions, budgets, goals, or documents automatically invalidates your cache so stale numbers are never returned.
- *(Note: The `/insights` web page queries `/api/v1/ai/spending-insights`, which always computes fresh live totals and does not use Redis caching.)*