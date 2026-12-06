# SmartShelf AI — Comprehensive QA & Test Report

**Generated**: 2026-12-06  
**Scope**: Backend business logic, REST APIs, SQLite3 persistence, multi-agent workflow, Groq Cloud safety & failure handling, Auth/RBAC guards, and Frontend routing/timeout/responsive layout verification.

---

## 1. Bugs Found & Fixed During Testing

1. **Missing Backend Unauthorized Access & Role-Based Enforcement (Category 15)**
   - **Finding**: While `frontend/src/components/auth/RouteGuards.jsx` enforced UI route redirects, FastAPI lacked `/api/auth/*` endpoints, signed session verification, and role-based approval guards on shop-owner endpoints.
   - **Fix**: Created [auth_service.py](file:///c:/Users/vpusu/OneDrive/Desktop/SmartShelf/SmartShelf-AI/backend/services/auth_service.py) and [auth.py](file:///c:/Users/vpusu/OneDrive/Desktop/SmartShelf/SmartShelf-AI/backend/routes/auth.py) with salted `pbkdf2_sha256` password hashing, HMAC-SHA256 bearer/cookie tokens, `/api/auth/register`, `/api/auth/login`, `/api/auth/logout`, `/api/auth/me` (`401 Unauthorized`), optional global `REQUIRE_AUTH` middleware in [app.py](file:///c:/Users/vpusu/OneDrive/Desktop/SmartShelf/SmartShelf-AI/backend/app.py), and `require_owner_approval_role` (`403 INSUFFICIENT_PERMISSIONS` for `'staff'` role) on approval routes in [records.py](file:///c:/Users/vpusu/OneDrive/Desktop/SmartShelf/SmartShelf-AI/backend/routes/records.py), [agents.py](file:///c:/Users/vpusu/OneDrive/Desktop/SmartShelf/SmartShelf-AI/backend/routes/agents.py), and [workflow.py](file:///c:/Users/vpusu/OneDrive/Desktop/SmartShelf/SmartShelf-AI/backend/routes/workflow.py).
2. **Missing Frontend HTTP Request Timeout Handling (Category 16)**
   - **Finding**: `apiRequest()` in [apiClient.js](file:///c:/Users/vpusu/OneDrive/Desktop/SmartShelf/SmartShelf-AI/frontend/src/services/apiClient.js) called `fetch()` without an `AbortController` timeout.
   - **Fix**: Added default `timeoutMs = 30000` with `AbortController` signal cancellation and explicit `"Request timed out after <ms>ms"` error reporting.

---

## 2. Test Coverage Matrix (17 Categories)

| # | Category | Verification Source | Result |
|---:|---|---|---|
| 1 | Frontend page navigation | Headless Google Chrome CDP (`verify_chrome_e2e.mjs`) + Vite SSR (`verify_all_frontend.mjs`): unauthenticated `/products` → `/login` redirect, live `/register` onboarding, all 15 workspace sidebar routes clicked on desktop (`1280×800`) + interactive `/products` add & `/agent` pipeline run, `0` JS exceptions / `0` console errors | **PASS** |
| 2 | Product CRUD | `test_smartshelf_complete.py::test_product_and_batch_crud_lifecycle` & `verify_product_batch_apis.py` | **PASS** |
| 3 | Batch CRUD | `test_smartshelf_complete.py::test_product_and_batch_crud_lifecycle` & `verify_product_batch_apis.py` | **PASS** |
| 4 | SQLite3 persistence | `test_smartshelf_complete.py::test_sqlite_persistence_survives_app_restart` (full `create_app()` restart on shared DB) | **PASS** |
| 5 | Sales recording | `test_smartshelf_complete.py::test_sales_fefo_blocks_expired_and_negative_stock` & `verify_sales_stock_apis.py` | **PASS** |
| 6 | Expiry calculations | `test_smartshelf_complete.py::test_expiry_boundaries_and_stock_rotation_agent` (`-5` to `+16` boundary days) | **PASS** |
| 7 | FEFO logic | `test_smartshelf_complete.py` (`LOT-ROT-FIRST` → `MID` → `SAFE`, expired excluded) & `verify_stock_rotation_agent.py` | **PASS** |
| 8 | Alert generation | `test_smartshelf_complete.py::test_alert_generation_no_duplicates_and_read_status` & `verify_alert_agent.py` | **PASS** |
| 9 | Expiry prediction | `test_smartshelf_complete.py::test_expiry_prediction_math_and_estimate_labelling` | **PASS** |
| 10 | Product relationship analysis | `test_smartshelf_complete.py::test_relationships_profit_calculations_and_combo_campaigns` (3 factual co-purchases) | **PASS** |
| 11 | Profit calculations | `test_smartshelf_complete.py` (exact `profit_per_unit`, `profit_margin_pct`, `expected_revenue`, `net_financial_outcome`) | **PASS** |
| 12 | Combo campaign recommendations | `test_smartshelf_complete.py` & `verify_sales_marketing_agent.py` & `verify_complete_workflow.py` (`pending` owner drafts) | **PASS** |
| 13 | Groq API failure handling | `test_smartshelf_complete.py::test_groq_failure_timeout_handling_and_api_key_safety` (`429`, `401`, `502`, `503`, `504`, `python_rules` fallback) | **PASS** |
| 14 | Invalid inputs | `test_smartshelf_complete.py::test_invalid_inputs_return_structured_422` | **PASS** |
| 15 | Unauthorized access | `test_smartshelf_complete.py::test_unauthorized_access_and_role_guards` (`401` anon/tampered/wrong-pass, `403` staff approval block, `REQUIRE_AUTH=true`) + live HTTP `anon_me=401` | **PASS** |
| 16 | API timeout handling | `GroqService` `APITimeoutError` (`504 GROQ_TIMEOUT`) & `apiClient.js` `AbortController` (`Request timed out after 40ms` verified in Node) | **PASS** |
| 17 | Responsive frontend | Headless Google Chrome CDP (`1280×800` desktop across 15 routes & `390×844` mobile across 9 routes + hamburger slide-over drawer), `scrollWidth <= innerWidth + 2` verified (`0` horizontal overflow), `oxlint` (`0` warnings / `0` errors across 73 files), `vite build` (`2288` modules) | **PASS** |

---

## 3. Critical Business & Security Invariants Verified

- **No expired batch is sold**: Direct sale (`batch_id` pointing to expired lot) returns `400`; auto-FEFO allocation skips expired lots; `StockRotationAgent`, `ExpiryPredictionAgent`, `SalesMarketingAgent`, and `PreventionStrategiesAgent` quarantine expired lots and never recommend sale or markdown.
- **No duplicate alerts are generated**: Repeated `AlertAgent` runs create `0` duplicate alerts (`expiry_alerts_created=0`, `low_stock_alerts_created=0`).
- **Negative stock is prevented**: Attempting to sell `16` units when sellable stock is `15` returns `400` and preserves pre-sale batch quantities atomically.
- **Profit calculations are correct**: Verified `profit_per_unit = selling_price - purchase_cost`, `profit_margin_pct`, `expected_revenue = expected_units_sold * effective_unit_price`, and `net_financial_outcome = expected_gross_profit - estimated_unsold_loss - campaign_cost + companion_gross_profit_contribution`.
- **Predicted values are labelled clearly**: `ExpiryPredictionAgent` sets `is_estimate = True`, returns `confidence_level` / `confidence_score` / `unsold_range`, and includes explicit `"estimate"` disclaimers.
- **Groq API key is not exposed**: `redact_secrets` masks `gsk_*` and runtime `GROQ_API_KEY` values; `/api/ai/status` and `/health` never serialize the key.
- **Data remains saved after restart**: Closing `TestClient` and re-instantiating `create_app()` on the same SQLite3 file preserves all products, decremented batch quantities, sales invoices, alerts, campaigns, recommendations, and workflow execution logs.

---

## 4. Command Execution Summary

- `.\.venv\Scripts\python.exe -m compileall -q ...` → exit code `0`
- `.\.venv\Scripts\python.exe -m unittest discover -s tests -v` → `Ran 10 tests — OK` (exit code `0`)
- `.\.venv\Scripts\python.exe -u verify_complete_workflow.py` → `COMPLETE INTEGRATED WORKFLOW TESTS PASSED!` (exit code `0`)
- `.\.venv\Scripts\python.exe -u verify_semantic_retrieval.py` → `SEMANTIC RETRIEVAL MODULE TESTS PASSED!` (exit code `0`)
- `npm run lint` (`oxlint`) → `Found 0 warnings and 0 errors.` (73 files)
- `npm run build` (`vite build`) → `✓ 2288 modules transformed.`, `✓ built in 5.88s`
- `node verify_all_frontend.mjs` → `ALL FRONTEND ROUTES & TIMEOUT CHECKS PASSED (17 routes verified)` (exit code `0`)
- Live HTTP check (`uvicorn` + `vite`) → `FINAL LIVE CHECK PASSED: fe=200 anon_me=401 auth_me=final_owner@smartshelf.ai` (exit code `0`)
- Headless Google Chrome CDP E2E (`verify_chrome_e2e.mjs` against live `uvicorn` + `vite`) → `CHROME HEADLESS E2E & RESPONSIVE QA PASSED! { desktopRoutesVerified: 15, mobileRoutesVerified: 9, mobileHamburgerOk: true, uncaughtExceptions: 0, consoleErrors: 0 }` (exit code `0`); additionally verified live Groq `429` TPM fallback to `python_rules` with `200 OK` during rapid UI navigation.
