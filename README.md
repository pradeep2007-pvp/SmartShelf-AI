# SmartShelf AI

**Agentic Product Expiry Monitoring, Waste Prevention, and Profit Optimization Platform**

SmartShelf AI is a full-stack retail grocery and perishable inventory platform combining **lot-level SQLite3 traceability**, strict **First Expiry, First Out (FEFO)** enforcement, **seven specialized AI agents**, **Groq Cloud** (`openai/gpt-oss-120b`) structured reasoning with deterministic Python fallbacks, and optional **Hugging Face + FAISS** semantic retrieval behind a responsive **React 19** web interface.

---

## Key Features

- **Lot-Level Product & Batch Governance**: Manage SKUs, suppliers, aisles, purchase costs, selling prices, and individual lot expiry dates (`Products`, `Batches`, `Stock_Movements`).
- **5-Tier Deterministic Expiry Classification**: Automatically buckets every batch into `expired` (`< 0d`), `critical` (`0–2d`), `high` (`3–7d`), `medium` (`8–15d`), and `safe` (`> 15d`).
- **Strict FEFO Sales & Hard Guards**: Automatically allocates non-expired lots in `expiry_date ASC` order on every checkout (`POST /api/sales`), hard-blocking expired batches (`400`) and negative stock (`400`) inside atomic SQLite transactions.
- **Deduplicated Alerts & Background Monitoring**: Runs `AlertAgent` on-demand and on a 60-second background schedule (`AlertSchedulerService`) with unique `dedup_key` prevention and persistent `Daily_Inventory_Summaries`.
- **Coordinated 7-Agent Pipeline (`POST /api/workflow/run`)**:
  1. `InventoryMonitoringAgent` — Health score, low/excess stock detection, multi-batch audit.
  2. `ExpiryPredictionAgent` — Sales velocity forecasting & sequential FEFO drain (`is_estimate = True`, confidence tiers).
  3. `AlertAgent` — Deduplicated expiry/shortage notifications & daily snapshot upsert.
  4. `StockRotationAgent` — FEFO sell-first shelf queue & `Stock_Rotation_History`.
  5. `InventoryInsightsAgent` — Category mix, fast/slow movers, wastage & shortage analytics.
  6. `SalesMarketingAgent` — Factual POS co-purchase mining (`support`, `lift`) + 4-strategy profit simulator (`regular_pricing`, `individual_discount`, `combo_offer`, `stock_clearance`).
  7. `PreventionStrategiesAgent` — 8 unified waste-prevention categories saved in `AI_Recommendations` + `Prevention_Strategy_Items`.
- **Shop-Owner Approval Gate & RBAC**: Draft campaigns and recommendations remain `pending` until explicitly approved or rejected by an `'owner'` or `'manager'` (`'staff'` receives `403 INSUFFICIENT_PERMISSIONS`).
- **Semantic Retrieval & AI Store Copilot**: Optional `sentence-transformers/all-MiniLM-L6-v2` + FAISS `IndexIDMap2(IndexFlatIP)` vector search re-hydrated strictly from live SQLite records.
- **Hardened Security & Graceful Fallback**: Salted `pbkdf2_sha256` password hashing, HMAC-SHA256 bearer/HttpOnly cookie sessions, brute-force login lockout (`429`), parameterized SQLite queries, strict CORS allowlists, `gsk_*` key redaction, `AbortController` timeouts (`30s`), and automatic `python_rules` fallback if Groq API is unconfigured, rate-limited, or timed out.

---

## Architecture Overview

```text
React 19 + Vite (:5173)  ──HTTP/JSON + Cookie/Bearer──▶  FastAPI (:8000)
                                                           ├── Security & RBAC Middleware
                                                           ├── Business Services & Agent Dispatch
                                                           ├── 7 Specialized Agents (Pure-Python Math)
                                                           ├── GroqService (openai/gpt-oss-120b, backend-only key)
                                                           ├── SemanticService (all-MiniLM-L6-v2 + FAISS)
                                                           └── SQLite3 WAL Database (16 tables)
```

For deep architectural diagrams, schema definitions, mathematical formulas, API tables, and all 17 page screenshots, see:
- [Complete Technical Documentation](documentation/TECHNICAL_DOCUMENTATION.md)
- [QA & Test Report](documentation/TEST_REPORT.md)

---

## Tech Stack

- **Frontend**: React `^19.3.1`, React Router `^7.18.7`, Tailwind CSS `^4.3.5`, Lucide React `^1.88.0`, Vite `^8.4.0`, `oxlint`
- **Backend**: Python `3.11+`, FastAPI, Uvicorn, Pydantic v2, `pydantic-settings`, `python-dotenv`, `httpx`
- **Database**: SQLite3 (`WAL` mode, `PRAGMA foreign_keys = ON`)
- **AI / Vector Search**: Groq Python SDK (`openai/gpt-oss-120b`), `sentence-transformers`, `faiss-cpu`

---

## Project Structure

```text
SmartShelf-AI/
├── backend/
│   ├── agents/             # 7 specialized autonomous agents + BaseSmartShelfAgent + prompts
│   ├── routes/             # FastAPI routers (auth, products, batches, sales, expiry, alerts, agents, ai, semantic, workflow)
│   ├── services/           # Business logic, agent dispatch, workflow coordinator, auth, groq, semantic, scheduler
│   ├── tests/              # Automated Python unittest suites (functional + security)
│   ├── utils/              # Config, exceptions, logging secret redaction, 5-tier expiry helpers
│   ├── app.py              # FastAPI app factory & security middleware
│   ├── main.py             # ASGI entrypoint re-exporting `app` for `gunicorn main:app`
│   ├── database.py         # WAL SQLite connection manager & schema migrations
│   ├── gunicorn.conf.py    # Production Gunicorn + UvicornWorker ASGI configuration
│   ├── Procfile            # Process entrypoint for Render / Railway / PaaS hosts
│   ├── requirements.txt
│   └── .env.example
├── database/
│   └── schema.sql          # Relational DDL for core tables
├── documentation/
│   ├── TECHNICAL_DOCUMENTATION.md
│   ├── TEST_REPORT.md
│   └── screenshots/        # 17 full-resolution UI captures
├── frontend/
│   ├── src/
│   │   ├── components/     # Layout, navigation, route guards, shared UI widgets
│   │   ├── pages/          # 17 workspace and authentication pages
│   │   └── services/       # Centralized fetch client (apiClient.js) + domain services
│   ├── .env.example
│   ├── package.json
│   └── vercel.json         # Vercel Vite build + SPA fallback routing rules
├── render.yaml             # Render Blueprint with persistent /var/data SQLite disk
└── .gitignore
```

---

## Quick Start & Setup Instructions

### 1. Backend Setup (`SmartShelf-AI/backend`)

```powershell
cd SmartShelf-AI/backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `SmartShelf-AI/backend/.env` as needed:

```env
HOST=127.0.0.1
PORT=8000
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

# Optional: add your Groq Cloud API key (kept backend-only; deterministic python_rules run without it)
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-120b

# Optional Semantic Search (Hugging Face + FAISS)
SEMANTIC_RETRIEVAL_ENABLED=true

# Security (enable REQUIRE_AUTH=true and set a persistent secret for production)
REQUIRE_AUTH=false
AUTH_SECRET_KEY=
```

Start the FastAPI backend:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/health`
- Interactive Swagger docs: `http://127.0.0.1:8000/docs`

### 2. Frontend Setup (`SmartShelf-AI/frontend`)

Open a second terminal:

```powershell
cd SmartShelf-AI/frontend
npm install
```

Create `SmartShelf-AI/frontend/.env`:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_ENABLE_BACKEND_AUTH=true
```

Run the Vite development server:

```powershell
npm run dev
```

Open `http://localhost:5173` in your browser, register an `'owner'` account on `/register`, and begin adding products, batches, POS sales, or launching the coordinated pipeline on `/agent`.

### 3. Production Deployment (Backend on Render/PaaS + Frontend on Vercel)

#### Backend (Gunicorn + `UvicornWorker` + Persistent SQLite3 Disk)
- Use the provided [render.yaml](render.yaml), [backend/Procfile](backend/Procfile), and [backend/gunicorn.conf.py](backend/gunicorn.conf.py), or run Gunicorn directly from `SmartShelf-AI/backend`:
  ```bash
  gunicorn main:app -c gunicorn.conf.py
  # or directly without gunicorn.conf.py:
  gunicorn main:app -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:$PORT --workers 1
  ```
- Mount a **persistent disk** (e.g., `/var/data` in `render.yaml`) so SQLite data survives container restarts/redeploys:
  - `DATABASE_URL=sqlite:////var/data/smartshelf.db`
  - `SEMANTIC_INDEX_PATH=/var/data/semantic.faiss`
- Set required production environment variables in your hosting dashboard (never commit `.env`):
  - `ENVIRONMENT=production`, `DEBUG=false`, `REQUIRE_AUTH=true`
  - `AUTH_SECRET_KEY=<random-32+-byte-secret>`
  - `GROQ_API_KEY=<your-groq-api-key>`
  - `CORS_ORIGINS=https://your-vercel-app.vercel.app` (exact origin, no wildcard `*`)
  - Keep `WEB_CONCURRENCY=1` when using SQLite3 so `AlertSchedulerService`, login throttling, and WAL writes remain single-process safe.
- Verify backend connectivity via `GET https://<your-backend-host>/health` and `GET https://<your-backend-host>/docs`.

#### Frontend (React + Vite on Vercel)
- Build locally first to verify static output:
  ```powershell
  cd SmartShelf-AI/frontend
  npm run build
  ```
- Import the `frontend/` root directory into **Vercel** (uses [frontend/vercel.json](frontend/vercel.json) SPA rewrite rules so direct route refreshes like `/products` or `/agent` resolve cleanly).
- Configure Vercel environment variables:
  - `VITE_API_BASE_URL=https://<your-backend-host>`
  - `VITE_ENABLE_BACKEND_AUTH=true`
- Update `CORS_ORIGINS` on the backend to include your exact Vercel HTTPS URL, then verify `/register`, `/login`, `/api/auth/me`, and `/agent` end-to-end.

---

## Running Automated Tests

### Backend Unit, Security, Workflow & Semantic Suites

From `SmartShelf-AI/backend`:

```powershell
# Complete business logic & security hardening tests (16 tests)
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Coordinated 7-agent end-to-end integration test
.\.venv\Scripts\python.exe -u verify_complete_workflow.py

# Semantic retrieval (all-MiniLM-L6-v2 + FAISS + RAG) verification
.\.venv\Scripts\python.exe -u verify_semantic_retrieval.py
```

### Frontend Lint & Build

From `SmartShelf-AI/frontend`:

```powershell
npm run lint
npm run build
```
