# Locust Load Testing Suite for SmartShelf AI

Non-destructive, read-only load testing script with a built-in Prometheus exporter on port `9646`.

## Simulated Operations (Verified Against Backend Routes)

| Task Weight | Endpoint | Purpose |
|---|---|---|
| 6x | `GET /api/products` | Product catalog listing + dynamic ID/term discovery |
| 4x | `GET /api/stock/inventory`, `/api/stock/low-stock`, `/api/batches` | Inventory & batch availability checks |
| 4x | `GET /api/sales/summary`, `/api/sales/product-summary`, `/api/workflow/status`, `/api/recipes/dashboard` | Dashboard & analytics summaries |
| 4x | `GET /expiry/summary`, `/expiry/upcoming`, `/expiry/alerts`, `/api/alerts/summaries` | Expiry alert & daily summary retrieval (non-mutating) |
| 3x | `GET /api/products?search=[query]` | Product catalog search |
| 3x | `GET /api/products/[id]`, `/api/products/[id]/batches` | Single product detail & batch breakdown |
| 3x | `GET /health` | Health & DB connectivity probe |
| 2x | `GET /api/auth/config`, `/api/auth/me` | Auth config & session check |
| 2x | `GET /api/suppliers` | Supplier directory listing |
| 1x | `GET /api/db/tables` | Schema table count & monitoring check |

*Optional login:* If `SMARTSHELF_TEST_EMAIL` and `SMARTSHELF_TEST_PASSWORD` (or `SMARTSHELF_ACCESS_TOKEN`) are set in environment variables, each user authenticates via `POST /api/auth/login` once in `on_start()`.

## Safety Guarantees

- **Zero write/destructive endpoints** (`POST /api/products`, `POST /api/sales`, `DELETE`, `PATCH`, `POST /api/workflow/run` are intentionally excluded).
- **Zero Groq quota consumption** (expensive AI endpoints are excluded).
- **No hardcoded credentials or credential logging**.

## Quick Commands (Windows PowerShell)

### Headless Baseline Test (10 users, 2 minutes)

```powershell
$env:SMARTSHELF_TARGET_HOST = "https://YOUR-BACKEND-URL.onrender.com"
locust -f performance-monitoring/locust/locustfile.py `
  --host=$env:SMARTSHELF_TARGET_HOST `
  --users 10 `
  --spawn-rate 2 `
  --run-time 2m `
  --headless `
  --csv=performance-monitoring/reports/run_10users
```

### Interactive Web UI

```powershell
locust -f performance-monitoring/locust/locustfile.py --host=https://YOUR-BACKEND-URL.onrender.com
```
Open `http://localhost:8089`. Prometheus scrapes `http://localhost:9646/metrics` while Locust runs.
