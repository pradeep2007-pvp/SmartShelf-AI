# SmartShelf AI — Complete Technical Documentation

**System**: SmartShelf AI — Agentic Product Expiry Monitoring, Waste Prevention, and Profit Optimization Platform  
**Version**: 0.1.0  
**Target Environment**: Retail Grocery & Perishable Inventory Operations (React 19 + FastAPI + SQLite3 + Groq Cloud + Optional FAISS Semantic Retrieval)  

---

## Table of Contents

1. [Project Abstract](#1-project-abstract)
2. [Introduction](#2-introduction)
3. [Problem Statement](#3-problem-statement)
4. [Objectives](#4-objectives)
5. [Existing System](#5-existing-system)
6. [Proposed System](#6-proposed-system)
7. [Functional Requirements](#7-functional-requirements)
8. [Non-Functional Requirements](#8-non-functional-requirements)
9. [Technology Stack](#9-technology-stack)
10. [System Architecture](#10-system-architecture)
11. [Database Schema and Relationships](#11-database-schema-and-relationships)
12. [Agent Architecture](#12-agent-architecture)
13. [Expiry Prediction Methodology](#13-expiry-prediction-methodology)
14. [Product Relationship Analysis Methodology](#14-product-relationship-analysis-methodology)
15. [Sales and Marketing Profit Optimization](#15-sales-and-marketing-profit-optimization)
16. [API Documentation](#16-api-documentation)
17. [Screenshots of All Pages](#17-screenshots-of-all-pages)
18. [Testing Results](#18-testing-results)
19. [Deployment Instructions](#19-deployment-instructions)
20. [Limitations](#20-limitations)
21. [Conclusion](#21-conclusion)
22. [Future Enhancements](#22-future-enhancements)
23. [References](#23-references)

---

## 1. Project Abstract

**SmartShelf AI** is a full-stack retail inventory governance, product expiry prevention, and revenue optimization platform designed for grocery stores, supermarkets, and perishable goods retailers. The platform combines deterministic Python business calculations backed by an ACID-compliant **SQLite3** relational database with **seven specialized autonomous AI agents** and optional **Groq Cloud** (`openai/gpt-oss-120b`) structured reasoning plus **Hugging Face + FAISS** semantic retrieval.

Unlike traditional point-of-sale (POS) and inventory tools that track aggregate SKU stock counts without batch-level expiry visibility, SmartShelf AI monitors every individual product lot (`Batches`), enforces **First Expiry, First Out (FEFO)** stock rotation, blocks the sale of expired batches at both the allocation layer and database transaction boundary, prevents negative stock atomically, forecasts unsold units before expiry using historical sales velocity, mines co-purchase relationships from multi-item POS invoices, evaluates net profit outcomes across four recovery strategies (`regular_pricing`, `individual_discount`, `combo_offer`, `stock_clearance`), and consolidates eight waste-prevention strategies behind a **role-protected shop-owner approval workflow** (`403 INSUFFICIENT_PERMISSIONS` for non-owner staff accounts). Every agent communicates cleanly through Python service contracts (`backend/services/agent_dispatch_service.py` and `backend/services/workflow_service.py`) without direct agent-to-agent module imports, producing structured execution logs (`Workflow_Execution_Logs`, `Workflow_Stage_Logs`) and deterministic fallback summaries whenever Groq Cloud is unconfigured, rate-limited, or timed out.

---

## 2. Introduction

Managing perishable retail inventory requires balancing customer availability against spoilage loss. Dairy items, cold-pressed juices, bakery goods, fresh seafood, and ambient packaged items arrive in discrete supplier shipments carrying distinct batch numbers, unit purchase costs, and expiration dates. Without systematic tracking at the batch level, shop floor staff frequently place newer deliveries at the front of display shelves, leaving older stock behind until it expires—turning recoverable retail revenue directly into shrink and disposal cost.

SmartShelf AI addresses this operational gap through an integrated multi-tier web application:

- **Frontend Presentation Layer (`frontend/`)**: A responsive React 19 + Vite 8 + Tailwind CSS v4 single-page application offering 17 dedicated routes covering authentication, executive KPI dashboards, product and batch CRUD, FEFO stock rotation planning, 5-tier expiry monitoring, stock ledger movements, deduplicated alerts, FEFO POS sales recording, marketing strategy simulation, 8-strategy waste prevention governance, end-to-end AI pipeline tracing, inventory insights, Hugging Face + FAISS semantic search, and an AI Store Copilot chat interface.
- **Backend Application & Security Layer (`backend/`)**: A FastAPI REST server (`uvicorn`) enforcing Pydantic v2 request/response validation, parameterized SQLite3 queries, PBKDF2-HMAC-SHA256 salted password hashing, HMAC-SHA256 bearer/HttpOnly cookie session tokens, brute-force login lockout protection, strict CORS whitelisting, HTTP security headers, secret redaction in logs, and RBAC owner approval enforcement.
- **Autonomous Agent & Data Layer (`backend/agents/`, `backend/services/`, `database/`)**: Seven decoupled agents coordinated by `workflow_service.py` over a 16-table SQLite3 database (`database/smartshelf.db`) and supplemented by Groq Cloud JSON-mode generation (`GroqService`) and an optional semantic vector store (`SemanticService` using `sentence-transformers/all-MiniLM-L6-v2` and `faiss-cpu`).

---

## 3. Problem Statement

Retail store owners and inventory managers face recurring operational and financial losses caused by fragmented tooling:

1. **Lack of Batch-Level Expiry Granularity**: Standard spreadsheets or basic POS software track total product stock (`quantity_on_hand`), hiding the fact that 12 units of yogurt expire tomorrow while 30 units expire in three weeks.
2. **Accidental Sale of Expired Goods**: Without transactional expiry enforcement during POS checkout, staff can inadvertently sell expired items, risking food safety violations and customer distrust.
3. **Manual & Reactive Markdowns**: Shop owners often discover near-expiry stock too late and apply arbitrary blanket discounts that erode margins without checking whether a co-purchased bundle (`combo_offer`) or clearance markdown produces a better net profit outcome.
4. **Noisy or Duplicate Operational Alerts**: Naïve polling scripts repeatedly insert duplicate warnings on every cron tick, flooding staff screens and obscuring real risks.
5. **Unsafe AI Automation**: Blindly letting an LLM mutate shelf prices, purge inventory, or hallucinate sales patterns/co-purchases introduces severe financial risk. AI recommendations must remain **strictly advisory estimates**, grounded in database facts and gated by explicit shop-owner approval.

---

## 4. Objectives

The engineering objectives of SmartShelf AI are:

1. **Batch-Level Traceability & FEFO Enforcement**: Track every incoming delivery in `Batches` with supplier provenance, cost, quantity, and expiry date, and enforce **First Expiry, First Out** allocation on every stock-out and sale transaction while blocking expired lots (`remaining_days < 0`) and negative stock (`quantity < 0`).
2. **Deterministic 5-Tier Expiry Classification**: Classify all stock consistently across five risk bands (`expired`, `critical`, `high`, `medium`, `safe`) driven by calendar day deltas relative to the current date.
3. **Zero-Duplicate Alerting & Daily Summaries**: Run a background scheduler (`AlertSchedulerService` every 60 seconds by default) and on-demand `AlertAgent` scans that deduplicate active alerts and automatically resolve stale ones when stock is replenished or sold.
4. **Statistical & Velocity-Driven Expiry Forecasting**: Predict `expected_sales`, `estimated_unsold_quantity`, `unsold_range`, and `estimated_wastage_cost` per batch using historical POS sales velocity and FEFO multi-batch capacity consumption, explicitly labelled with `is_estimate = True` and confidence scores.
5. **Factual Co-Purchase Mining & Profit Optimization**: Discover product relationships strictly from multi-item POS invoices (`Sale_Items`)—never fabricating affinity scores—and compare four recovery strategies numerically to maximize net financial outcome.
6. **Clean Service-Contract Agent Orchestration**: Connect all 7 specialized agents via `agent_dispatch_service.py` and `workflow_service.py` with zero direct agent-to-agent imports, persistent execution/stage logs, and owner-only RBAC approval controls.
7. **Graceful LLM Degradation & Semantic Grounding**: Integrate Groq Cloud (`openai/gpt-oss-120b`) strictly server-side with timeouts, retries, key redaction, and deterministic `python_rules` fallback if Groq fails or is unconfigured, optionally enriched via FAISS cosine retrieval.

---

## 5. Existing System

Conventional small-to-medium retail inventory systems exhibit the following structural drawbacks:

- **Manual Shelf Audits & Paper Logs**: Staff physically check printed "best-by" dates aisle by aisle; human oversight misses slow-moving items tucked behind fresh cartons.
- **Aggregate-Only Inventory Counters**: POS databases deduct `Product.stock -= qty` globally without linking the deduction to `batch_id` or `expiry_date`.
- **Disconnected Analytics**: Sales reports sit in accounting exports, supplier bills sit in folders, and discount decisions rely on guesswork rather than marginal gross-profit minus wastage-loss math.
- **Siloed LLM Prototypes**: Many AI prototypes pass raw unvalidated prompts directly to third-party APIs or allow an AI chat agent to invent SKUs, prices, or approval state without database verification or security controls.

---

## 6. Proposed System

SmartShelf AI replaces manual audits and disconnected spreadsheets with a **deterministic-first, AI-assisted closed-loop architecture**:

| Dimension | Existing Manual / POS Systems | Proposed SmartShelf AI Platform |
|---|---|---|
| **Inventory Granularity** | Single aggregate stock counter per SKU | Lot-level `Batches` table with `batch_number`, `expiry_date`, `purchase_price`, and `Stock_Movements` ledger |
| **Checkout Deduction** | Decrements global stock blindly | Enforces strict FEFO across non-expired lots in an atomic SQLite `BEGIN IMMEDIATE` / `db_transaction()` lock |
| **Expired Stock Handling** | Can still be rung up at register | Hard-blocked at API & service level (`400 Bad Request`); quarantined in all agent reports |
| **Forecasting** | Static reorder point or intuition | Per-batch sales velocity + trend/CV confidence + FEFO sequential window consumption |
| **Promotions** | Ad-hoc markdowns without margin math | Quantitative 4-strategy comparison (`regular`, `individual_discount`, `combo_offer`, `stock_clearance`) backed by real POS invoice co-purchases |
| **AI Governance** | Unverified text completions | Strict backend-only Groq JSON schema validation (`Pydantic`), `python_rules` fallback, and shop-owner RBAC (`owner` / `admin`) approval queue |
| **Security** | Cleartext configs or open endpoints | PBKDF2-SHA256 hashes, signed bearer/cookie tokens, brute-force lockout, parameterized SQL, CORS restriction, security headers |

---

## 7. Functional Requirements

1. **Authentication & Role Governance (`FR-01`)**:
   - Register users (`/api/auth/register`) with `email`, `full_name`, strong `password` (`>= 8` chars, letters + numbers), and role (`owner`, `manager`, `staff`).
   - Sign in (`/api/auth/login`), verify session (`/api/auth/me`), and log out (`/api/auth/logout`).
   - Enforce owner/manager RBAC (`require_owner_approval_role`) on recommendation and marketing campaign approvals.
2. **Product & Supplier Management (`FR-02`)**:
   - Create, list, filter by category/search, inspect, update, and delete products (`Products`) and suppliers (`Suppliers`).
   - Track SKU uniqueness, description, aisle, cost price, selling price, and low-stock threshold.
3. **Batch Management & 5-Tier Expiry Classification (`FR-03`)**:
   - Create, update, inspect, and delete product lots (`Batches`) with manufacturing/expiry dates and initial/remaining quantities.
   - Automatically classify every batch into `expired`, `critical`, `high`, `medium`, or `safe`.
4. **Stock-In / Stock-Out & FEFO Sales Recording (`FR-04`)**:
   - Record manual stock-in adjustments (creating new batches) and stock-out deductions (`Stock_Movements`).
   - Record multi-item sales invoices (`Sales`, `Sale_Items`) using automatic FEFO allocation or validated batch selection while blocking expired batches and negative stock.
5. **Deduplicated Expiry & Low-Stock Alerting (`FR-05`)**:
   - Scan batches and aggregate sellable stock to generate deduplicated alerts (`Alerts`) with active/archived filtering, single-alert read toggle, bulk mark-all-read, and daily summaries (`Daily_Inventory_Summaries`).
6. **Specialized Multi-Agent Analysis (`FR-06`)**:
   - Execute seven dedicated AI agents independently or via one coordinated pipeline (`POST /api/workflow/run`):
     - `InventoryMonitoringAgent`
     - `ExpiryPredictionAgent`
     - `AlertAgent`
     - `StockRotationAgent` (plus persistent `Stock_Rotation_History`)
     - `InventoryInsightsAgent`
     - `SalesMarketingAgent` (Product Relationship Analysis + 4-Strategy Profit Optimization + Draft Campaign Creation)
     - `PreventionStrategiesAgent` (8 unified prevention strategies persisted in `AI_Recommendations` + `Prevention_Strategy_Items`)
7. **Shop-Owner Approval Workflow & Execution Auditing (`FR-07`)**:
   - Queue draft campaigns (`Marketing_Campaigns.approval_status = 'pending'`) and prevention recommendations (`AI_Recommendations.approval_status = 'pending'`) until explicitly approved or rejected by an authorized user.
   - Persist run-level and per-stage telemetry in `Workflow_Execution_Logs` and `Workflow_Stage_Logs`.
8. **Semantic Retrieval & AI Assistant (`FR-08`)**:
   - Synchronize SQLite entities (`Products`, `Daily_Inventory_Summaries`, `Marketing_Campaigns`, `AI_Recommendations`) into a 384-dimensional FAISS index, support natural-language semantic search, and answer store questions in AI Assistant chat with live Groq grounding and SQLite fallback.

---

## 8. Non-Functional Requirements

1. **Reliability & Data Integrity**: All multi-table writes (sales + batch decrements + stock movements, workflow stage persistence) execute inside atomic SQLite transactions (`db_transaction()` with rollback on exception and `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA busy_timeout = 5000`).
2. **Fault Tolerance & Resilience**: Groq API outages (`429` rate limit, `401` auth error, `502`/`503` service failure, `504` timeout, or Pydantic schema mismatch) must never crash business endpoints; every analytical agent seamlessly falls back to deterministic `python_rules` output.
3. **Security & Privacy**: Zero plaintext secrets in code or logs (`redact_secrets` masks `gsk_*` keys); zero SQL string interpolation in application queries (all queries parameterized); timing-safe HMAC session verification; brute-force login throttling (`429` after 5 failed attempts for 60 seconds); `X-Frame-Options: DENY` and `X-Content-Type-Options: nosniff` headers.
4. **Performance & Timeout Safety**: Frontend requests enforce an explicit `AbortController` timeout (`30000ms` default in `apiClient.js`); backend Groq calls enforce configurable `GROQ_TIMEOUT_SECONDS=25.0` and `GROQ_MAX_RETRIES=2`; semantic embeddings only re-encode rows whose SHA-256 content hash changed.
5. **Usability & Responsiveness**: Mobile (`390x844`) slide-over drawer navigation and desktop (`1280x800` / `1440x900`) multi-column workspace grids with zero horizontal overflow (`scrollWidth <= innerWidth + 2`).
6. **Maintainability**: Strict separation between FastAPI routes (`routes/`), domain/orchestration services (`services/`), autonomous agents (`agents/`), Pydantic contracts (`schemas.py`), and shared pure-Python rules (`utils/`).

---

## 9. Technology Stack

All versions listed below were directly verified in `SmartShelf-AI/frontend/package.json` and the active Python virtual environment (`SmartShelf-AI/backend/.venv`):

| Layer | Technology | Declared / Installed Version | Purpose in SmartShelf AI |
|---|---|---|---|
| **Frontend UI** | React + React DOM | `^19.3.1` | Component-based SPA across 17 workspace and auth pages |
| **Routing** | React Router DOM | `^7.18.7` | Client-side navigation, `ProtectedRoute` and `GuestOnlyRoute` guards |
| **Styling & Icons** | Tailwind CSS (`@tailwindcss/vite`) + Lucide React | `^4.3.5` / `^1.88.0` | Responsive dark/light analytical workspace UI and crisp SVG iconography |
| **Frontend Build / Lint** | Vite + oxlint | `^8.4.0` (`v8.4.1`) / `^1.94.0` | Fast HMR dev server, production bundling (`dist/`), zero-warning linting |
| **Backend Runtime** | Python + FastAPI + Uvicorn | `3.11.9` / `fastapi 0.165.2` / `uvicorn 0.55.0` | Asynchronous ASGI REST API, OpenAPI/Swagger (`/docs`), lifespan scheduler |
| **Validation & Config** | Pydantic + pydantic-settings + python-dotenv | `2.14.4` / `2.16.4` / `1.2.4` | Strict request/response schemas, typed `.env` loading, LLM JSON validation |
| **Relational Storage** | SQLite3 + SQLAlchemy (DB engine / metadata config) | Python stdlib `sqlite3` / `SQLAlchemy 2.1.10` | ACID batch inventory, sales invoices, alerts, audit logs, users (`WAL` mode) |
| **LLM Inference** | Groq Python SDK (`groq`) | `1.7.0` (`openai/gpt-oss-120b`) | Server-side JSON-mode natural-language reasoning, explanations, store chat |
| **Semantic Vector Search** | `sentence-transformers` + `faiss-cpu` + `numpy` | `6.3.0` (`all-MiniLM-L6-v2`) / `faiss-cpu 1.16.1` | Optional 384-dim cosine similarity indexing linked strictly to live SQLite row IDs |
| **Automated QA** | Python `unittest`, FastAPI `TestClient`, `httpx`, Node.js, Google Chrome CDP | `httpx 0.29.0` | Backend unit/security suite, workflow verification, SSR & headless browser E2E |

---

## 10. System Architecture

### 10.1 How React, Python (FastAPI), SQLite3, and Groq Cloud Communicate

```mermaid
flowchart LR
    subgraph Client["React 19 Frontend (Vite SPA :5173)"]
        UI["Pages & Components<br/>(Dashboard, Sales POS, Marketing, AI Pipeline)"]
        API["apiClient.js<br/>(fetch + credentials: include + 30s AbortController)"]
        UI --> API
    end

    subgraph Server["Python FastAPI Backend (Uvicorn :8000)"]
        MW["Security & Auth Middleware<br/>(CORS, Security Headers, Optional REQUIRE_AUTH)"]
        Routes["FastAPI Routers<br/>(/api/auth, /products, /batches, /sales, /agents, /workflow, /ai, /semantic)"]
        Services["Business & Coordination Services<br/>(product, batch, sales, alerts, auth, agent_dispatch, workflow)"]
        Agents["7 Specialized Agents<br/>(Pure-Python Deterministic Math + Prompt Builders)"]
        GroqSvc["GroqService<br/>(Timeout=25s, Retries=2, Key Redaction, Pydantic JSON Check)"]
        SemSvc["SemanticService<br/>(all-MiniLM-L6-v2 + FAISS IndexIDMap2)"]

        MW --> Routes --> Services
        Services --> Agents
        Agents --> GroqSvc
        Services --> SemSvc
    end

    subgraph Data["Local Persistence"]
        DB[("SQLite3 Database<br/>(smartshelf.db, WAL mode, 16 tables)")]
        FAISS[("FAISS Vector Index<br/>(semantic.faiss)")]
    end

    subgraph External["External Inference API"]
        GroqCloud["Groq Cloud API<br/>(openai/gpt-oss-120b)"]
    end

    API -- "HTTPS/HTTP JSON + Bearer / HttpOnly Cookie" --> MW
    Services <-- "Parameterized SQL (db_transaction)" --> DB
    Agents <-- "Parameterized SQL Snapshots & Writes" --> DB
    SemSvc -- "Hash Check & Row Hydration" --> DB
    SemSvc <-- "Vector Add / Remove / IP Search" --> FAISS
    GroqSvc -- "HTTPS API (Backend-Only GROQ_API_KEY)" --> GroqCloud
```

**Step-by-Step Inter-Component Communication Flow**:

1. **React Frontend → Python Backend (`frontend/src/services/apiClient.js`)**:
   - The React SPA reads `VITE_API_BASE_URL` at build/dev time and sends JSON HTTP requests via `fetch()` with `credentials: 'include'` (carrying the HttpOnly `smartshelf_session` cookie automatically) and optional `Authorization: Bearer <token>` header.
   - An explicit `AbortController` timer aborts hung requests after `timeoutMs` (default `30000ms`), translating network failures or FastAPI structured error envelopes (`{ "success": false, "error": { "code", "message", "details" } }`) into clean UI error states.
   - Vite handles client-side development serving on port `5173`, while FastAPI's `CORSMiddleware` strictly allows configured origins (`CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`) and rejects wildcard `*` alongside credentials.
2. **Python Backend → SQLite3 (`backend/database.py`)**:
   - FastAPI routers delegate to service modules or `agent_dispatch_service.py`, never embedding SQL inside HTTP route handlers directly.
   - Every database operation uses `db_transaction()` (parameterized `?` placeholders only, `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA busy_timeout = 5000`). On exceptions inside a transaction block, SQLite rolls back atomically; on clean exit, it commits.
   - At server startup (`lifespan` hook in `backend/app.py`), `init_db()` ensures core tables exist, and `AlertSchedulerService` launches a background daemon thread running `AlertAgent` periodically (`ALERT_SCHEDULER_INTERVAL_SECONDS=60.0`).
3. **Python Agents → Groq Cloud (`backend/services/groq_service.py`)**:
   - **API Key Isolation**: `GROQ_API_KEY` lives exclusively in `backend/.env` (excluded from Git via `.gitignore`) and is never sent to React or serialized in `/api/ai/status` or `/health`.
   - **Deterministic First, LLM Second**: Every agent first calculates exact inventory metrics, 5-tier expiry counts, velocity projections, co-purchase lift/support, and profit scenarios in pure Python from SQLite3 rows. Only *after* computing verified ground-truth numbers does an agent optionally ask `GroqService.generate_structured_json()` to produce JSON-mode executive summaries, strategy rationales, or chat answers constrained strictly to supplied facts.
   - **Validation & Resilience**: Groq's output is stripped of optional markdown fences and validated against strict Pydantic schemas (`GroqInventoryAnalysis`, `GroqExpiryPredictionAnalysis`, `GroqMarketingBrief`, `GroqPreventionBrief`, `GroqAssistantChatResponse`, etc.). If Groq returns `429` (rate limit), `401` (bad key), `504` (timeout), malformed JSON, or Pydantic schema mismatch, `GroqService` logs redacted metadata (`redact_secrets`) and agents return `explanation_source: "python_rules"` seamlessly with `200 OK`.
4. **Python Semantic Retrieval ↔ SQLite3 + FAISS (`backend/services/semantic_service.py`)**:
   - When `SEMANTIC_RETRIEVAL_ENABLED=true`, `SemanticService` builds canonical text documents from SQLite rows (`Products`, `Daily_Inventory_Summaries`, `Marketing_Campaigns`, `AI_Recommendations`), compares SHA-256 `content_hash` values tracked in `Semantic_Vector_Links`, and stores 384-dimensional unit-normalized `float32` vectors (`sentence-transformers/all-MiniLM-L6-v2`) inside FAISS `IndexIDMap2(IndexFlatIP)`.
   - Search queries return matching FAISS vector IDs, which are **always re-hydrated live from SQLite3** (and stale rows automatically pruned) so stale prices or deleted products can never be served.

### 10.2 Multi-Agent Orchestration Pipeline

```mermaid
flowchart TD
    SQL[("SQLite3 Baseline<br/>Products, Batches, Sales, Suppliers, Alerts")] --> S1["Stage 1: SQLite Baseline Snapshot"]
    S1 --> S2["Stage 2: InventoryMonitoringAgent<br/>(Health Score, Low/Excess Stock, Multi-Batch Oversight)"]
    S2 --> S3["Stage 3: ExpiryPredictionAgent<br/>(Velocity Forecast, Trend/CV, FEFO Batch Drain)"]
    S3 --> S4["Stage 4: AlertAgent<br/>(Deduplicated Expiry & Low-Stock Alerts + Daily Summary)"]
    S4 --> S5["Stage 5: StockRotationAgent<br/>(FEFO Sell-First Queue, Immediate Attention, Expired Exclusion)"]
    S5 --> S6["Stage 6: InventoryInsightsAgent<br/>(Category Mix, Fast/Slow Movers, Shortages, Wastage)"]
    S3 --> S7["Stage 7: Product Relationship Analysis<br/>(POS Co-Purchases & Complementary Matching)"]
    S2 & S3 & S7 --> S8["Stage 8: SalesMarketingAgent<br/>(4-Strategy Profit Optimization & Draft Campaigns)"]
    S2 & S3 & S4 & S5 & S6 & S8 --> S9["Stage 9: PreventionStrategiesAgent<br/>(8 Unified Strategies Stored in AI_Recommendations)"]
    S9 --> S10["Stage 10: ApprovalGovernanceService<br/>(Shop-Owner Pending Approval Queue + Non-Blocking Semantic Sync)"]
```

---

## 11. Database Schema and Relationships

SmartShelf AI uses **16 SQLite3 tables**: 10 core relational tables defined in `SmartShelf-AI/database/schema.sql`, plus 6 operational tables initialized/ensured idempotently by backend services (`Users`, `Daily_Inventory_Summaries`, `Stock_Rotation_History`, `Prevention_Strategy_Items`, `Semantic_Vector_Links`, `Workflow_Execution_Logs`, and `Workflow_Stage_Logs`—with `Users` also synced during `auth_service.ensure_users_table()`). Foreign keys are enforced (`PRAGMA foreign_keys = ON`) with `CHECK` constraints guaranteeing non-negative stock, non-negative prices, valid risk tiers, and controlled approval states.

### 11.1 Entity-Relationship Diagram

```mermaid
erDiagram
    Suppliers ||--o{ Products : "supplies (SET NULL)"
    Products ||--o{ Batches : "has lots (CASCADE)"
    Products ||--o{ Sale_Items : "sold in (RESTRICT)"
    Sales ||--o{ Sale_Items : "contains lines (CASCADE)"
    Batches ||--o{ Sale_Items : "allocated via FEFO (RESTRICT)"
    Products ||--o{ Stock_Movements : "logs (CASCADE)"
    Batches ||--o{ Stock_Movements : "tracks lot delta (CASCADE)"
    Products ||--o{ Alerts : "triggers (CASCADE)"
    Batches ||--o{ Alerts : "batch expiry alert (CASCADE)"
    Products ||--o{ AI_Recommendations : "targeted by (CASCADE)"
    Batches ||--o{ AI_Recommendations : "optional lot target (SET NULL)"
    AI_Recommendations ||--o| Prevention_Strategy_Items : "extends strategy detail (CASCADE)"
    Products ||--o{ Stock_Rotation_History : "rotated in (CASCADE)"
    Batches ||--o{ Stock_Rotation_History : "recommended lot (CASCADE)"
    Workflow_Execution_Logs ||--o{ Workflow_Stage_Logs : "records steps (CASCADE)"
    Users }o..o{ Marketing_Campaigns : "owner/manager approves (RBAC)"
```

### 11.2 Complete Table Definitions

| # | Table Name | Origin | Primary Columns & Constraints | Key Relationships |
|---:|---|---|---|---|
| 1 | `Users` | `auth_service.py` | `id`, `email` (`UNIQUE`), `full_name`, `password_hash` (`pbkdf2_sha256$...`), `role` (`'owner'\|'manager'\|'staff'`), `is_active`, `created_at` | Authenticated via HMAC tokens; `owner`/`manager` unlock RBAC approvals |
| 2 | `Suppliers` | `schema.sql` | `id`, `name`, `contact_name`, `phone`, `email`, `lead_time_days` (`>= 0`), `notes`, `created_at` | Referenced by `Products.supplier_id` (`ON DELETE SET NULL`) |
| 3 | `Products` | `schema.sql` + migration | `id`, `sku` (`UNIQUE`), `name`, `description`, `category`, `aisle`, `supplier_id`, `purchase_cost` (`>= 0`), `selling_price` (`>= 0`), `low_stock_threshold` (`>= 0`), `created_at`, `updated_at` | Parent of `Batches`, `Sale_Items`, `Stock_Movements`, `Alerts`, `AI_Recommendations`, `Stock_Rotation_History` |
| 4 | `Batches` | `schema.sql` | `id`, `product_id`, `batch_number`, `manufactured_date`, `expiry_date`, `initial_quantity` (`>= 0`), `quantity` (`>= 0`), `purchase_price` (`>= 0`), `received_at`, `notes`, `UNIQUE(product_id, batch_number)` | Enforces `quantity >= 0` at DB level; indexed on `expiry_date` and `(product_id, expiry_date)` for FEFO |
| 5 | `Sales` | `schema.sql` | `id`, `invoice_number` (`UNIQUE`), `sold_at`, `total_amount` (`>= 0`), `notes` | Parent invoice header for `Sale_Items` |
| 6 | `Sale_Items` | `schema.sql` | `id`, `sale_id`, `product_id`, `batch_id`, `quantity` (`> 0`), `unit_price` (`>= 0`), `line_total` (`>= 0`) | Records exact lot (`batch_id`) consumed per line item for FEFO audit & co-purchase mining |
| 7 | `Stock_Movements` | `schema.sql` | `id`, `product_id`, `batch_id`, `movement_type` (`'IN'\|'OUT'\|'SALE'\|'ADJUSTMENT'\|'EXPIRED_DISPOSAL'`), `quantity_change` (`!= 0`), `reason`, `created_at` | Immutable movement ledger across restocks, adjustments, and FEFO sales |
| 8 | `Alerts` | `schema.sql` | `id`, `product_id`, `batch_id`, `alert_type` (`'expired'\|'critical'\|'high'\|'low_stock'`), `message`, `is_read` (`0\|1`), `archived` (`0\|1`), `dedup_key` (`UNIQUE`), `created_at`, `updated_at` | Unique `dedup_key` prevents duplicate active alerts; indexed on `(archived, is_read, alert_type)` |
| 9 | `Marketing_Campaigns` | `schema.sql` | `id`, `campaign_name`, `campaign_type` (`'discount'\|'bundle'\|'clearance'\|'promotion'`), `product_ids_json`, `discount_pct` (`0..100`), `expected_revenue`, `expected_cost`, `approval_status` (`'pending'\|'approved'\|'rejected'`), `approved_at`, `created_at` | Holds draft campaigns from `SalesMarketingAgent` awaiting shop-owner decision |
| 10 | `AI_Recommendations` | `schema.sql` | `id`, `product_id`, `batch_id`, `recommendation_type` (`'discount'\|'bundle'\|'rotation'\|'reorder'\|'prevention'\|'other'`), `recommended_action`, `discount_pct` (`0..100`), `projected_impact`, `ai_explanation`, `source` (`'python_rules'\|'groq'\|'hybrid'`), `approval_status` (`'pending'\|'approved'\|'rejected'`), `approved_at`, `created_at` | Stores AI/prevention advisories gated by `approval_status` |
| 11 | `Daily_Inventory_Summaries` | `alert_agent.py` | `id`, `summary_date` (`UNIQUE`), `total_products`, `total_batches`, `total_sellable_units`, `total_expired_units`, `expired_alerts_count`, `critical_alerts_count`, `high_risk_alerts_count`, `low_stock_alerts_count`, `active_alerts_count`, `summary_text`, `created_at` | Daily rollups upserted by `AlertAgent` and indexed into FAISS |
| 12 | `Stock_Rotation_History` | `stock_rotation_agent.py` | `id`, `product_id`, `recommended_batch_id`, `batch_number`, `remaining_quantity`, `expiry_date`, `priority_level` (`'immediate_attention'\|'standard_fefo'`), `action_taken`, `notes`, `created_at` | Audit log of shelf rotations performed by store staff |
| 13 | `Prevention_Strategy_Items` | `prevention_strategies_agent.py` | `id`, `recommendation_id` (`UNIQUE`), `dedup_key` (`UNIQUE`), `strategy_key` (8 allowed enums), `risk_level`, `problem_identified`, `expected_benefit`, `estimated_financial_impact`, `metadata_json`, `created_at`, `updated_at` | Rich metadata extending `AI_Recommendations` with `dedup_key` idempotency |
| 14 | `Semantic_Vector_Links` | `semantic_service.py` | `vector_id` (`PRIMARY KEY`), `source_table`, `source_id`, `content_hash`, `embedding_model`, `updated_at`, `UNIQUE(source_table, source_id)` | Maps FAISS 64-bit integer IDs directly to live SQLite primary keys |
| 15 | `Workflow_Execution_Logs` | `workflow_service.py` | `id`, `run_uuid` (`UNIQUE`), `trigger`, `status` (`'running'\|'completed'\|'completed_with_warnings'\|'failed'`), `include_ai`, `create_draft_campaigns`, `total_duration_ms`, `stages_completed`, `stages_failed`, `summary_json`, `error_message`, `started_at`, `completed_at` | Stores end-to-end coordinated pipeline execution telemetry |
| 16 | `Workflow_Stage_Logs` | `workflow_service.py` | `id`, `workflow_run_id`, `step_order`, `stage_key`, `agent_name`, `status` (`'completed'\|'degraded'\|'failed'\|'skipped'`), `duration_ms`, `metrics_json`, `error_message`, `created_at` | Per-agent execution timing, metrics, and error records per workflow run |

---

## 12. Agent Architecture

Every specialized agent in `backend/agents/` subclasses `BaseSmartShelfAgent` (`backend/agents/base_agent.py`), exposes `AgentMetadata(name, role, version)`, computes all numeric indicators deterministically from SQLite3 rows first, and **never imports another agent module directly**. Inter-agent orchestration flows exclusively through service contracts in `backend/services/agent_dispatch_service.py` and `backend/services/workflow_service.py`.

| # | Agent Class & File | Core Purpose | Key Inputs | Key Deterministic Outputs & Side Effects |
|---:|---|---|---|---|
| 1 | **`InventoryMonitoringAgent`** (`inventory_monitoring_agent.py`) | Evaluates SQLite inventory health, calculates storewide `health_score`, detects low-stock shortages (`<= low_stock_threshold`), flags excess stock (`> 14d velocity * excess_multiplier` or excess days of supply), tracks recent `Stock_Movements`, and audits multi-batch SKUs for FEFO spread. | `Products`, `Batches`, 14-day `Sale_Items`, `Stock_Movements` | Health summary metrics, `low_stock_products`, `excess_stock_products`, `multi_batch_products`, anomaly list, optional Groq explanation |
| 2 | **`ExpiryPredictionAgent`** (`expiry_prediction_agent.py`) | Forecasts expected sales before expiry vs. projected unsold stock per batch using historical POS sales velocity, variance/trend adjustment, and FEFO multi-batch queue consumption. | `Products`, `Batches`, lookback `Sale_Items` (default `30` days) | Batch-level predictions explicitly tagged `is_estimate = True`, `confidence_level` (`high`/`medium`/`low`), `unsold_range`, `estimated_wastage_cost`, quarantined expired summary |
| 3 | **`AlertAgent`** (`alert_agent.py`) | Continuously scans active batches and product stock levels (both via 60s `AlertSchedulerService` and explicit calls) to emit deduplicated alerts and archive resolved warnings. | `Batches` (`expired`, `critical`, `high`), `Products` (`low_stock_threshold`) | Zero-duplicate active `Alerts`, auto-archived resolved rows, upserted `Daily_Inventory_Summaries` snapshot |
| 4 | **`StockRotationAgent`** (`stock_rotation_agent.py`) | Enforces First Expiry, First Out (`expiry_date ASC, id ASC`) shelf ordering strictly on non-expired sellable lots, highlights immediate-attention batches (`<= 7` days), excludes expired batches from sale recommendations, and records staff execution actions. | Active `Batches` (`quantity > 0`), `Products` | FEFO sell-first queue, per-product rotation plan, quarantined expired list, `Stock_Rotation_History` audit records |
| 5 | **`InventoryInsightsAgent`** (`inventory_insights_agent.py`) | Produces executive daily/weekly intelligence across category stock distribution, fast movers vs. slow movers, expiry risk concentrations, shrinkage/wastage exposure, sales channel patterns, and procurement alerts. | `Products`, `Batches`, `Sale_Items`, `Stock_Movements` | Category breakdown, velocity tiers, wastage summary, shortage candidates, Groq strategic insight summary |
| 6 | **`SalesMarketingAgent`** (`sales_marketing_agent.py`) | Performs POS co-purchase relationship mining and evaluates 4 financial strategies (`regular_pricing`, `individual_discount`, `combo_offer`, `stock_clearance`) per at-risk batch to create `pending` draft promotional campaigns. | `Sale_Items`, `Products`, `Batches`, `ExpiryPredictionAgent` projections | Factual co-purchase pairs (`support`, `lift`), complementary category matches, profit-comparison table, `Marketing_Campaigns` (`approval_status='pending'`) |
| 7 | **`PreventionStrategiesAgent`** (`prevention_strategies_agent.py`) | Synthesizes outputs from all upstream agents into **8 actionable waste-prevention categories** (`fefo_rotation`, `smart_discount`, `combo_offer`, `demand_forecast`, `stock_redistribution`, `smart_purchasing`, `shelf_priority`, `wastage_analysis`), persisting deduplicated pending recommendations. | Upstream `stage_reports` (or dispatched service runs) across agents 1–6 | Upserted rows in `AI_Recommendations` + `Prevention_Strategy_Items` awaiting explicit `owner`/`manager` approval |

> [!IMPORTANT]
> **Agent Safety Guardrails**: No agent ever alters prices, deletes batches, approves its own campaigns, or recommends selling expired goods (`remaining_days < 0`). Every expired batch is strictly assigned `"quarantine"` / `"Disposal / Supplier Return Review"`.

---

## 13. Expiry Prediction Methodology

### 13.1 Pure-Python 5-Tier Expiry Risk Classification (`backend/utils/expiry_utils.py`)

For every batch, remaining shelf life in calendar days is computed as:

$$\text{remaining\_days} = (\text{expiry\_date} - \text{reference\_date}).\text{days}$$

Batches are classified identically across CRUD views, alerts, FEFO sales, stock rotation, and predictions:

| Condition (`remaining_days`) | Risk Tier (`risk_level`) | Sellable (`sell_allowed`) | Operational Treatment |
|---|---|---|---|
| `< 0` | `"expired"` | `False` | Hard-blocked at POS checkout; quarantined from FEFO rotation and markdowns |
| `0 .. 2` | `"critical"` | `True` | Immediate FEFO shelf front + critical alert + urgent clearance/bundle candidate |
| `3 .. 7` | `"high"` | `True` | Priority FEFO + high-risk alert + targeted discount or combo promotion candidate |
| `8 .. 15` | `"medium"` | `True` | Monitor sales velocity & preventive gentle bundle/rotation |
| `> 15` | `"safe"` | `True` | Normal shelf stock; eligible to anchor bundles or standard restock cycles |

### 13.2 Batch Velocity Forecasting & FEFO Capacity Drain (`backend/agents/expiry_prediction_agent.py`)

Using historical `Sale_Items` inside `lookback_days` (default `30` days), `ExpiryPredictionAgent` computes per-product sales statistics:

1. **Active Observation Span**:
   $$\text{span\_days} = \max\Big(1,\; \min\big(\text{lookback\_days},\; (\text{today} - \text{first\_sale\_day}).\text{days} + 1\big)\Big)$$
2. **Baseline Daily Velocity & Variability**:
   $$\bar{v} = \frac{\text{total\_sold}}{\text{span\_days}}, \qquad \text{CV} = \begin{cases} \frac{\sigma_{\text{daily}}}{\bar{v}} & \text{if } \bar{v} > 0 \text{ and series length} \ge 2 \\ 0.5 & \text{otherwise} \end{cases}$$
3. **Trend & Variability Adjustment**:
   - When `active_sale_days >= 4` (or `span_days >= 7` and `transaction_count >= 4`), the window splits into a recent half (`split_window = max(2, min(7, span_days // 2))`) and prior half, computing `trend_multiplier = max(0.6, min(1.5, recent_avg / prior_avg))` and blending:
     $$\text{forecast\_daily} = \max(0.0,\; 0.35 \cdot \bar{v} + 0.65 \cdot \text{recent\_avg})$$
     tagged `forecast_method = "trend_and_variability_adjusted"`.
   - With sparse history (`total_sold > 0`), `forecast_daily = avg_daily` (`"simple_daily_average"`); with zero history, `forecast_daily = 0.0` (`"no_sales_history"`).
4. **Confidence Score & Label Transparency**:
   - **`high`** (`score >= 0.75`): `max(0.75, 0.92 - CV * 0.2)` when `active_sale_days >= 7` and `CV <= 0.65`.
   - **`medium`** (`score >= 0.52`): `max(0.52, 0.76 - min(0.2, CV * 0.12))` when `active_sale_days >= 3` or (`total_sold >= 5` and `span_days >= 3`).
   - **`low`**: `0.35 + min(0.12, active_sale_days * 0.05)` with sparse sales, or `0.25` when no sales history exists.
   - Every prediction sets `is_estimate = True` and exposes `unsold_range = { min, expected, max }` derived from `upper_daily` and `lower_daily` velocity bounds.
5. **Sequential FEFO Queue Consumption**:
   Because an older batch is consumed *before* a fresher batch of the same product, sellable batches for each SKU are sorted in FEFO order (`expiry_date ASC, id ASC`), tracking `days_consumed_by_prior_batches`:
   $$\text{effective\_window\_days} = \max(0.0,\; \text{remaining\_days} - \text{days\_consumed\_by\_prior\_batches})$$
   - For non-expired lots (`remaining_days >= 0`):
     $$\text{expected\_sales} = \min(\text{available\_qty},\; \text{forecast\_daily} \times \text{effective\_window\_days})$$
     $$\text{estimated\_unsold} = \max(0.0,\; \text{available\_qty} - \text{expected\_sales})$$
     $$\text{estimated\_wastage\_cost} = \text{estimated\_unsold} \times \text{unit\_cost}$$
   - Prior batch consumption advances `days_consumed_by_prior_batches += expected_sales / forecast_daily` when `forecast_daily > 0`.
   - Expired lots (`remaining_days < 0`) force `expected_sales = 0`, `estimated_unsold = available_qty`, and `recommended_strategy = "quarantine"`.

---

## 14. Product Relationship Analysis Methodology

`SalesMarketingAgent` (`backend/agents/sales_marketing_agent.py`) prevents hallucinated merchandising bundles by analyzing **actual multi-item invoices** stored in `Sale_Items`:

1. **Co-Purchase Transaction Mining**:
   - Groups `Sale_Items` rows by `sale_id`. Only invoices containing `>= 2` distinct `product_id`s contribute co-occurrence pairs (`co_purchase_counts[pair] += 1`).
   - For each pair `(A, B)`, computes statistical association metrics over `total_invoices`:
     $$\text{support} = \frac{\text{co\_count}}{\text{total\_invoices}}$$
     $$\text{lift} = \frac{\text{co\_count} / \text{invoice\_count}(A)}{\text{invoice\_count}(B) / \text{total\_invoices}}$$
   - **Priority Rule**: When recommending a bundle around `(A, B)`, if one SKU is urgent and sellable near expiry (`critical`, `high`, or `medium`) and the other is not—or expires sooner—the near-expiry SKU is assigned as `primary_product` and the fast/companion SKU as `companion_product`, preserving a factual `"co_purchased"` signal (`co_purchase_count > 0`).
2. **Strict Anti-Fabrication Complementary Fallback**:
   - If multi-item invoice history has not yet recorded a factual co-purchase for an urgent sellable SKU, the agent checks `COMPLEMENTARY_CATEGORIES` (e.g., `Dairy ↔ Bakery / Beverages / Snacks / Pantry`, `Produce ↔ Dairy / Pantry / Meat & Seafood`) paired with expiry proximity (`abs(primary_days_left - other_days_left) <= 10`).
   - Such suggestions are explicitly stamped `relationship_type = "complementary_category_suggestion"` with `co_purchase_count = 0`, `support = None`, `lift = None`, and an explicit factual transparency note: *"No multi-item co-purchase invoices recorded yet (0 fabricated patterns)."*

---

## 15. Sales and Marketing Profit Optimization

For every non-expired sellable batch with remaining shelf life `<= 15` days (`critical`, `high`, `medium`), `SalesMarketingAgent._evaluate_batch_profit_strategies()` computes unit economics directly from SQLite prices (`purchase_cost` fallback to `Product.purchase_cost`, `selling_price`):

$$\text{profit\_per\_unit} = \text{selling\_price} - \text{unit\_cost}$$
$$\text{profit\_margin\_pct} = \frac{\text{selling\_price} - \text{unit\_cost}}{\text{selling\_price}} \times 100 \quad (\text{when selling\_price} > 0)$$

It then evaluates **four competing scenario models** over `available_qty`, `base_expected_sold`, and `default_campaign_cost` (default `$2.00`):

| Strategy Key | Discount Rate (`discount_pct`) | Scenario Demand Uplift Assumption | Campaign Cost (`$`) | Financial Outcome Formula |
|---|---|---|---|---|
| `regular_pricing` | `0%` | Baseline `base_expected_sold` (`1.0x`) | `$0.00` | `(sold * (price - cost)) - (unsold * cost)` |
| `individual_discount` | `25%` (`critical`) or `15%` (`high`/`medium`) | `1.30x` (`critical`) or `1.20x` (`high`/`medium`) when `base_expected_sold > 0`; otherwise `0.0` | `default_campaign_cost` | `(sold * (eff_price - cost)) - (unsold * cost) - campaign_cost` |
| `combo_offer` *(requires companion)* | `12%` across bundle | `+40%` uplift (`co_purchased`) or `+25%` (`complementary`) when `base_expected_sold > 0`, capped up to `min(qty, 4.0)` conservative showcase if zero baseline velocity | `default_campaign_cost` | `expected_gross_profit - estimated_unsold_loss - campaign_cost + companion_gross_profit_contribution` |
| `stock_clearance` | `40%` | `1.55x` when `base_expected_sold > 0`; otherwise `0.0` | `default_campaign_cost + 2.50` | `(sold * (eff_price - cost)) - (unsold * cost) - campaign_cost` |

For every strategy:
- `expected_revenue = expected_units_sold * effective_unit_price`
- `expected_gross_profit = expected_units_sold * (effective_unit_price - unit_cost)`
- `estimated_unsold_loss = estimated_unsold_quantity * unit_cost`
- `net_financial_outcome = expected_gross_profit - estimated_unsold_loss - campaign_cost (+ companion_gross_profit_contribution)`

The optimizer picks:

$$\arg\max_{s \in \text{strategies}} \big(\text{net\_financial\_outcome}(s),\; -\text{estimated\_unsold\_quantity}(s)\big)$$

When `create_draft_campaigns = True` and the optimal strategy involves promotion/markdown/bundling (`combo_offer`, `individual_discount`, `stock_clearance`), a deduplicated `Marketing_Campaigns` row is inserted with `approval_status = 'pending'`, ensuring **no price or campaign executes without shop-owner approval**.

---

## 16. API Documentation

Interactive Swagger UI is served at `GET /docs` and ReDoc at `GET /redoc`. All error responses follow a uniform JSON envelope: `{ "success": false, "error": { "code": "...", "message": "...", "details": ... } }`.

### 16.1 Health, Authentication & RBAC

| Method & Path | Purpose | Auth / RBAC |
|---|---|---|
| `GET /`, `GET /health`, `GET /api/health` | Service status, uptime metadata, and SQLite3 connectivity check | Public |
| `POST /api/auth/register` | Creates user with salted PBKDF2-SHA256 hash (`email`, `full_name`, `password`, `role`) & issues token + HttpOnly cookie | Public |
| `POST /api/auth/login` | Verifies password with brute-force lockout protection (`429` after 5 failures) & issues bearer/cookie session | Public |
| `POST /api/auth/logout` | Clears `smartshelf_session` HttpOnly cookie | Public |
| `GET /api/auth/me` | Validates bearer token or session cookie and returns user profile (`401` if invalid/missing) | Authenticated (`401` on missing/invalid) |

### 16.2 Core Inventory, Batches, Expiry, Sales, Stock & Alerts

| Method & Path | Purpose | Notes |
|---|---|---|
| `POST /api/products`, `GET /api/products` | Create product or list/search/filter by category | SKU uniqueness enforced (`409` on duplicate) |
| `GET /api/products/{product_id}`, `PUT /api/products/{product_id}`, `DELETE /api/products/{product_id}` | Read, update, or cascade-delete product | Updates trigger non-blocking semantic sync if enabled |
| `GET /api/products/{product_id}/batches` | List FEFO-sorted batches for a specific product | Enriched with `remaining_days` and `risk_level` |
| `POST /api/batches`, `GET /api/batches` | Create/list batches with expiry classification filters | `UNIQUE(product_id, batch_number)` |
| `GET /api/batches/product/{product_id}`, `GET /api/batches/{batch_id}`, `PUT /api/batches/{batch_id}`, `DELETE /api/batches/{batch_id}` | Batch detail, quantity/expiry update, or deletion | Prevents negative quantities (`>= 0`) |
| `GET /expiry/risks`, `GET /expiry/expired`, `GET /expiry/upcoming`, `GET /expiry/summary`, `GET /expiry/alerts` *(also aliased `/api/expiry/*`)* | Pure-Python 5-tier expiry inspection & risk alert feed | Zero expired batches marked sellable |
| `GET /api/alerts` | List active or archived alerts (`archived`, `alert_type`, `is_read` filters) | Sorted by severity & recency |
| `PATCH /api/alerts/{alert_id}/toggle-read`, `POST /api/alerts/mark-all-read`, `GET /api/alerts/summaries` | Toggle alert read state, clear inbox unread state, inspect daily summaries | Persisted in SQLite3 |
| `POST /api/sales`, `GET /api/sales` | Record single/multi-item POS sale (`invoice_number`, `items[]`) or list sales | **Strict FEFO**: blocks expired lots (`400`) and negative stock (`400`) atomically |
| `GET /api/sales/summary`, `GET /api/sales/product-summary`, `GET /api/sales/{sale_id}` | Revenue rollups, product-level sales metrics, single invoice line detail | Feeds `ExpiryPredictionAgent` & `SalesMarketingAgent` |
| `POST /api/stock/in`, `POST /api/stock/out` | Record batch stock-in delivery or stock-out deduction/disposal | Inserts `Stock_Movements` audit row inside transaction |
| `GET /api/stock/movements`, `GET /api/stock/inventory`, `GET /api/stock/low-stock` | Audit movement ledger, aggregate sellable stock table, low-stock shortage list | Excludes expired stock from sellable totals |
| `GET /api/db/tables`, `POST/GET /api/suppliers` | Inspect active table row counts; manage supplier directory | Used by Product form supplier selector |
| `POST/GET /api/recommendations`, `PATCH /api/recommendations/{recommendation_id}/approval` | Store/list AI advisories; approve/reject | **RBAC**: `PATCH` requires `'owner'` or `'manager'` (`403` for `'staff'`) |
| `POST/GET /api/campaigns`, `PATCH /api/campaigns/{campaign_id}/approval` | Store/list marketing campaigns; approve/reject | **RBAC**: `PATCH` requires `'owner'` or `'manager'` (`403` for `'staff'`) |

### 16.3 AI Agents, Groq AI, Semantic Retrieval & Coordinated Workflow

| Method & Path | Purpose | Notes |
|---|---|---|
| `GET /api/ai/status` | Safe Groq runtime status (`configured`, `model`, `timeout_seconds`, `max_retries`) | Never exposes `GROQ_API_KEY` |
| `POST /api/ai/recommendations/generate`, `POST /api/ai/explain-risk`, `POST /api/ai/chat` | Structured Groq recommendations, natural-language batch risk explanation, store assistant chat | Automatic fallback to deterministic summaries on outage |
| `GET /api/agents/inventory-monitor`, `POST /api/agents/inventory-monitor/analyze` | Run `InventoryMonitoringAgent` (`include_ai_explanation`) | Health score, low/excess stock, multi-batch oversight |
| `GET /api/agents/expiry-prediction`, `POST /api/agents/expiry-prediction/analyze` | Run `ExpiryPredictionAgent` (`lookback_days`, `include_ai_explanation`) | Projections labeled `is_estimate=True` |
| `GET /api/agents/alerts-monitor`, `POST /api/agents/alerts-monitor/run` | Trigger `AlertAgent` scan & daily summary upsert | Zero duplicate active alerts |
| `GET /api/agents/stock-rotation`, `POST /api/agents/stock-rotation/history` | Run FEFO `StockRotationAgent` or log physical rotation confirmation | Strictly excludes expired lots |
| `GET /api/agents/inventory-insights`, `POST /api/agents/inventory-insights/analyze` | Run `InventoryInsightsAgent` (`lookback_days`, `include_ai_explanation`) | Category breakdown, velocity, shortages |
| `GET /api/agents/sales-marketing`, `POST /api/agents/sales-marketing/analyze` | Run `SalesMarketingAgent` (relationships, 4-strategy math, draft campaigns) | Drafts created in `pending` state |
| `GET /api/agents/prevention-strategies`, `POST /api/agents/prevention-strategies/analyze`, `PATCH /api/agents/prevention-strategies/{recommendation_id}/approval` | Generate 8-strategy prevention catalog or approve/reject item | **RBAC**: `PATCH` requires `'owner'` or `'manager'` (`403` for `'staff'`) |
| `GET /api/semantic/status`, `POST /api/semantic/sync`, `POST /api/semantic/search`, `POST /api/semantic/ask` | Inspect embedding/FAISS state, sync SQLite vectors, cosine similarity search, RAG question answering | Re-hydrates matches strictly from SQLite3 |
| `GET /api/workflow/status`, `POST /api/workflow/run`, `GET /api/workflow/runs/{run_id}` | List workflow history/run counts, execute full 10-stage pipeline across all 7 agents, inspect step-by-step trace | Persists `Workflow_Execution_Logs` & `Workflow_Stage_Logs` |
| `PATCH /api/workflow/approvals/recommendations/{recommendation_id}`, `PATCH /api/workflow/approvals/campaigns/{campaign_id}` | Owner-governed approval endpoints inside coordinated workflow panel | **RBAC**: requires `'owner'` or `'manager'` (`403` for `'staff'`) |

---

## 17. Screenshots of All Pages

All 17 screenshots below were captured cleanly at `1440x900` resolution from the live Vite (`127.0.0.1:5173`) + FastAPI (`127.0.0.1:8000`) application using Headless Google Chrome against realistic store seed data (`GreenValley Cold Chain`, 4 perishable & pantry SKUs, 6 lots spanning all 5 risk tiers, 3 POS co-purchase sales, and an executed `POST /api/workflow/run` pipeline).

### 17.1 Authentication & Onboarding

#### 1. Login Page (`/login`)
![Login Page](./screenshots/01_login.png)

#### 2. Register / Shop Onboarding Page (`/register`)
![Register Page](./screenshots/02_register.png)

### 17.2 Core Operations & Inventory Lifecycle

#### 3. Executive Dashboard (`/`)
![Dashboard](./screenshots/03_dashboard.png)

#### 4. Product Catalog Management (`/products`)
![Product Management](./screenshots/04_products.png)

#### 5. Batch Tracking & Expiry Assignment (`/batches`)
![Batch Management](./screenshots/05_batches.png)

#### 6. FEFO Stock Rotation Planner (`/stock-rotation`)
![Stock Rotation](./screenshots/06_stock_rotation.png)

#### 7. 5-Tier Expiry Monitor (`/expiry`)
![Expiry Monitoring](./screenshots/07_expiry_monitor.png)

#### 8. Sellable Inventory & Stock Movements (`/inventory`)
![Inventory Management](./screenshots/08_inventory.png)

#### 9. Deduplicated Alerts Inbox (`/alerts`)
![Alerts Page](./screenshots/09_alerts.png)

#### 10. POS FEFO Sales Recording (`/sales`)
![Sales Recording](./screenshots/10_sales.png)

### 17.3 Autonomous Agents, Profit Strategy & Semantic Intelligence

#### 11. Sales & Marketing Strategy Optimizer (`/marketing`)
![Marketing Strategy](./screenshots/11_marketing_strategy.png)

#### 12. 8-Strategy Waste Prevention & Owner Approval Queue (`/prevention`)
![Prevention Strategies](./screenshots/12_prevention_strategies.png)

#### 13. Coordinated AI Agent Pipeline & Execution Trace (`/agent`)
![AI Agent Pipeline](./screenshots/13_ai_pipeline.png)

#### 14. Operational Analytics Overview (`/analytics`)
![Analytics Overview](./screenshots/14_analytics.png)

#### 15. Inventory Insights Intelligence (`/inventory-insights`)
![Inventory Insights](./screenshots/15_inventory_insights.png)

#### 16. Semantic Retrieval (FAISS + Hugging Face Search & RAG) (`/semantic`)
![Semantic Search](./screenshots/16_semantic_search.png)

#### 17. AI Store Copilot Assistant (`/assistant`)
![AI Assistant](./screenshots/17_ai_assistant.png)

---

## 18. Testing Results

All automated and live tests reported below were executed cleanly against the finalized codebase with **zero failures** (`exit code 0`):

### 18.1 Automated Backend Business Logic, API & Security Suites

| Suite / Command | Scope Verified | Exact Observed Result |
|---|---|---|
| `.\.venv\Scripts\python.exe -m compileall -q ...` | Bytecode syntax & import compilation across `app.py`, `database.py`, `models.py`, `schemas.py`, `agents/`, `routes/`, `services/`, `utils/`, `tests/` | **PASS** (exit code `0`) |
| `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` | `test_smartshelf_complete.py` (`10` tests) + `test_security_hardening.py` (`6` tests) | **PASS** (`Ran 16 tests in 19.602s — OK`; exit code `0`) |
| `.\.venv\Scripts\python.exe -u verify_complete_workflow.py` | End-to-end 10-stage workflow integration, direct-import audit, DB logging, and owner approval | **PASS** (`agent_files_checked=10`, `direct_agent_imports=0`, `stages_completed=10`, `draft_campaigns_created=2`, `prevention_recs=18`, `workflow_runs_logged=3`) |
| `.\.venv\Scripts\python.exe -u verify_semantic_retrieval.py` | 384-dim `all-MiniLM-L6-v2` + FAISS `IndexIDMap2(IndexFlatIP)` sync, deletion pruning, RAG ask, chat grounding | **PASS** (`embedding_dim=384`, `backend=faiss`, `vectors_after_delete=5`, `rag_context_count=4`, `rag_source=groq`, `chat_semantic_hits=3`) |

### 18.2 Frontend Static Analysis, Production Build, E2E & Security Checks

| Check / Tool | Scope Verified | Exact Observed Result |
|---|---|---|
| `npm run lint` (`oxlint`) | All JavaScript/JSX files in `frontend/` | **PASS** (`Found 0 warnings and 0 errors.` across `73` files / `104` rules in `239ms`) |
| `npm run build` (`vite build`) | Production ESM + Tailwind CSS bundle | **PASS** (`2288 modules transformed.`, `index-Ba9BfUDV.css 47.43 kB`, `index-CpSHt4IX.js 568.24 kB`, built in `3.25s`) |
| Live Full-Stack Smoke Probe (`uvicorn` + `vite`) | Live HTTP check against `127.0.0.1:8000` & `127.0.0.1:5173` | **PASS** (`/health` `status=healthy, database=connected`, `/docs` `200`, frontend `200`, `/api/ai/status` omits key, anonymous `/api/auth/me` returns `401`) |
| Node Route/Timeout Harness *(scratch QA run)* | Server-side route rendering & `apiClient.js` timeout cancellation | **PASS** (`17` routes verified, `ProtectedRoute` redirect, `AbortController` `timeoutMs=40` verified) |
| Headless Google Chrome CDP E2E *(scratch QA run)* | Real Chrome rendering against live `uvicorn` + `vite`: auth onboarding, desktop (`1280x800`, 15 routes), mobile (`390x844`, 9 routes + hamburger drawer), live CRUD + `/agent` run | **PASS** (`desktopRoutesVerified: 15`, `mobileRoutesVerified: 9`, `mobileHamburgerOk: true`, `uncaughtExceptions: 0`, `consoleErrors: 0`) |
| Live HTTP Security Probe | Real FastAPI headers (`X-Content-Type-Options`, `X-Frame-Options`) & staff RBAC block | **PASS** (`nosniff=nosniff`, `xfo=DENY`, `staff_approval_status=403`) |

### 18.3 Critical Business & Security Invariants Verified

1. **No Expired Batch Sold**: Attempting to sell an expired lot returns `400`, and FEFO allocation automatically skips expired lots.
2. **Negative Stock Prevented**: Overselling sellable stock returns `400` and preserves pre-sale `Batches.quantity` inside an atomic SQLite transaction.
3. **Zero Duplicate Alerts**: Running `AlertAgent` repeatedly creates `0` duplicate alerts (`expiry_alerts_created=0`, `low_stock_alerts_created=0`).
4. **Estimated Projections Clearly Labelled**: `ExpiryPredictionAgent` marks outputs with `is_estimate = True`, confidence tiers/scores, and min/expected/max ranges.
5. **Groq Outages & Key Protection**: Simulated `429`, `401`, `502`, `503`, `504` (`APITimeoutError`) degrade cleanly to `python_rules`; `redact_secrets` masks `gsk_*` keys across logs and error payloads.
6. **SQLite3 Persistence Across Restart**: Re-creating the FastAPI app via `create_app()` on an existing `.db` preserves all products, decremented batch quantities, invoices, alerts, draft campaigns, prevention recommendations, and workflow logs.
7. **Unauthorized & Role Access Enforced**: Anonymous `/api/auth/me` returns `401`; brute-force login locks out with `429`; `'staff'` accounts receive `403 INSUFFICIENT_PERMISSIONS` on approval endpoints while `'owner'`/`'manager'` succeed; `.gitignore` excludes `.env`, `.venv/`, `*.db`, `*.faiss`, `__pycache__/`, `node_modules/`, and `dist/`.

Detailed bug remediation history is recorded in [TEST_REPORT.md](./TEST_REPORT.md).

---

## 19. Deployment Instructions

### 19.1 Prerequisites

- **Python**: `3.11+`
- **Node.js & npm**: Node `20+` and npm `10+`
- **Optional External Key**: Groq Cloud API key (`GROQ_API_KEY`) for LLM reasoning. Without it, all deterministic inventory, FEFO, expiry prediction, alerting, marketing profit math, and 8 prevention strategies still work using `python_rules`.
- **Optional First-Run Model Download**: Hugging Face downloads `sentence-transformers/all-MiniLM-L6-v2` (~90 MB) on initial semantic index sync when `SEMANTIC_RETRIEVAL_ENABLED=true`.

### 19.2 Backend Setup (`SmartShelf-AI/backend`)

1. Navigate to the backend directory and create a Python virtual environment:
   ```powershell
   cd SmartShelf-AI/backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Configure environment variables by copying `.env.example` to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
   Key variables in `backend/.env`:
   - `GROQ_API_KEY=<your-groq-key>` *(optional for deterministic mode; keep private)*
   - `GROQ_MODEL=openai/gpt-oss-120b`
   - `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`
   - `REQUIRE_AUTH=true` *(recommended for staging/production deployments)*
   - `AUTH_SECRET_KEY=<long-random-hex-or-base64-secret>` *(set a persistent secret in production so sessions survive restarts)*
   - `DATABASE_URL=` *(leave blank to use `SmartShelf-AI/database/smartshelf.db`, or set `sqlite:///...`)*
   - `SEMANTIC_RETRIEVAL_ENABLED=true` *(set `false` if deploying on minimal RAM environments without PyTorch/FAISS)*
3. Start the FastAPI server:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
   ```
   Verify health at `http://127.0.0.1:8000/health` and OpenAPI Swagger docs at `http://127.0.0.1:8000/docs`.

### 19.3 Frontend Setup (`SmartShelf-AI/frontend`)

1. Navigate to the frontend directory and install npm packages:
   ```powershell
   cd SmartShelf-AI/frontend
   npm install
   ```
2. Configure `.env` in `SmartShelf-AI/frontend/` pointing to the backend URL:
   ```env
   VITE_API_BASE_URL=http://127.0.0.1:8000
   ```
3. Run development server (`http://localhost:5173`) or build production static assets:
   ```powershell
   # Development
   npm run dev

   # Production static bundle (outputs to frontend/dist/)
   npm run build
   ```
4. For production hosting, serve `frontend/dist/` behind a reverse proxy (Nginx / Caddy / Cloudflare) over HTTPS, set `ENVIRONMENT=production`, `DEBUG=false`, `REQUIRE_AUTH=true`, a static `AUTH_SECRET_KEY`, and update `CORS_ORIGINS` to your exact HTTPS domain.

---

## 20. Limitations

1. **Single-Store Embedded Database (`SQLite3`)**: While WAL mode handles single-node grocery store concurrency reliably, multi-branch retail chains writing from dozens of distributed registers would benefit from migrating `DATABASE_URL` to PostgreSQL.
2. **Groq Rate Limits & Strict JSON Schema Sensitivity**: During live screenshot testing under rapid sequential UI calls to `openai/gpt-oss-120b`, Groq returned an upstream schema validation edge case (`recommendations.4.product_id Input should be greater than 0`) on one call and `429` TPM bursts on another. Both degraded gracefully to deterministic `python_rules` output (`200 OK`) without breaking functionality, though narrative Groq enrichment can intermittently fall back under tight free-tier token quotas.
3. **Scenario Elasticity Assumptions**: Profit optimization elasticity uplifts (`+20%` / `+30%` for individual discounts, `+40%` / `+25%` for bundles, `+55%` for clearance) are deterministic scenario heuristics rather than store-calibrated price-elasticity regressions.
4. **No Live Hardware Scanner / Payment Gateway Integration**: Barcode/QR scanning, fiscal receipt printers, and automatic e-commerce price pushes are outside current scope (all recommendations require manual shop-owner execution after approval).
5. **Default Development Auth Toggle**: `REQUIRE_AUTH` defaults to `false` in `.env.example` to simplify local development onboarding; staging/production operators **must** set `REQUIRE_AUTH=true` and configure a stable `AUTH_SECRET_KEY`.

---

## 21. Conclusion

SmartShelf AI demonstrates a practical, production-hardened blueprint for combining **deterministic retail inventory engineering** with **auditable multi-agent AI**. By anchoring every calculation in ACID-compliant SQLite3 lot records, enforcing hard guards against expired sales and negative stock, separating autonomous agents cleanly behind service contracts, quantifying bundle and markdown profitability before making suggestions, and protecting operational state behind RBAC owner approval and fallback-resilient Groq wrappers, the system transforms expiry prevention from reactive guesswork into a measurable profit-recovery pipeline.

---

## 22. Future Enhancements

1. **PostgreSQL & Multi-Store Branch Synchronization**: Add SQLAlchemy/Alembic migrations for centralized multi-branch inventory redistribution across sister stores.
2. **Barcode / GS1-128 & Expiry OCR Ingestion**: Parse supplier manifests and shelf barcode labels directly into `Batches` via webcam or handheld scanner input.
3. **Calibrated Price-Elasticity Learning**: Feed post-approval `Marketing_Campaigns` sell-through outcomes back into `SalesMarketingAgent` to replace static elasticity multipliers with store-specific historical lift curves.
4. **Automated Purchase Order Draft Export**: Convert `Smart Purchasing` recommendations into EDI/PDF/email supplier purchase orders upon owner click-to-approve.
5. **Dynamic Re-Scheduling & Email/Webhook Notifications**: Dispatch critical (`0–2 days`) and expired quarantine digests over Slack, WhatsApp Business API, or SMTP alongside the in-app alerts inbox.

---

## 23. References

1. **FastAPI Documentation** — Tiangolo, S. *FastAPI Framework & OpenAPI Specification*. https://fastapi.tiangolo.com/
2. **React 19 Documentation** — Meta Open Source. *React: The Library for Web and Native User Interfaces*. https://react.dev/
3. **SQLite3 Official Documentation** — Hipp, D. R. *Write-Ahead Logging (WAL), Foreign Key Constraints, and Parameterized Queries*. https://www.sqlite.org/docs.html
4. **Groq Cloud API Documentation** — Groq, Inc. *Chat Completions & JSON Object Structured Inference*. https://console.groq.com/docs
5. **Sentence-Transformers (`all-MiniLM-L6-v2`)** — Reimers, N., & Gurevych, I. *Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks*. https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2
6. **FAISS (Facebook AI Similarity Search)** — Johnson, J., Douze, M., & Jégou, H. *Billion-scale similarity search with GPUs / CPU `IndexFlatIP`*. https://github.com/facebookresearch/faiss
7. **Tailwind CSS v4** — Tailwind Labs. *Utility-First CSS Framework*. https://tailwindcss.com/
8. **OWASP Password Storage & REST Security Cheat Sheets** — OWASP Foundation (PBKDF2-HMAC-SHA256, CORS, Security Headers). https://cheatsheetseries.owasp.org/
