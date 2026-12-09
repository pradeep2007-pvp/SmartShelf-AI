# SmartShelf AI – Performance Testing, Prometheus & Grafana Suite

Standalone, zero-modification performance monitoring, load testing, and report-generation toolkit for **SmartShelf AI**.

> **Zero Application Modification Guarantee:** This suite lives completely outside `backend/` and `frontend/`. It does not add `/metrics` to FastAPI, alter database tables or Turso configuration, install packages into `backend/.venv`, or trigger destructive write/AI endpoints.

---

## Directory Structure

```text
performance-monitoring/
├── .env.example
├── .gitignore
├── requirements.txt
├── docker-compose.yml
├── README.md
├── locust/
│   ├── locustfile.py
│   └── README.md
├── prometheus/
│   ├── prometheus.yml
│   ├── blackbox.yml
│   └── targets/blackbox_targets.json
├── grafana/
│   ├── dashboards/smartshelf_performance_dashboard.json
│   └── provisioning/
│       ├── datasources/prometheus.yml
│       └── dashboards/dashboards.yml
├── scripts/
│   └── generate_report.py
└── reports/
    └── report_template.md
```

---

## Option A: Full Stack with Docker Compose (Locust + Prometheus + Blackbox + Grafana)

### 1. Create `.env`

```powershell
Copy-Item performance-monitoring\.env.example performance-monitoring\.env
# Edit performance-monitoring\.env to set:
#   SMARTSHELF_TARGET_HOST=https://YOUR-BACKEND-URL.onrender.com
#   GF_SECURITY_ADMIN_PASSWORD=<strong-password>
#   SMARTSHELF_TEST_EMAIL / SMARTSHELF_TEST_PASSWORD (optional test user when REQUIRE_AUTH=true)
```

### 2. Start Stack (Bound to `127.0.0.1` Only)

```powershell
docker compose -f performance-monitoring/docker-compose.yml --env-file performance-monitoring/.env up -d
```

### 3. Access UIs

| Service | Local URL | Notes |
|---|---|---|
| **Locust Web UI** | `http://127.0.0.1:8089` | Start interactive or headless tests |
| **Locust Prometheus Exporter** | `http://127.0.0.1:9646/metrics` | Live OpenMetrics scraped every 5s by Prometheus |
| **Prometheus** | `http://127.0.0.1:9090` | Query `smartshelf_locust_*` and `probe_*` metrics |
| **Grafana** | `http://127.0.0.1:3001` | Login required (`admin` + `GF_SECURITY_ADMIN_PASSWORD`). Dashboard: **SmartShelf AI – Performance Testing Report** |

### 4. Stop Stack (Volumes Persist)

```powershell
docker compose -f performance-monitoring/docker-compose.yml down
```

---

## Option B: Native Isolated Python Environment on Windows (Without Docker)

Use a separate `.venv` inside `performance-monitoring/` so the backend environment remains untouched:

```powershell
python -m venv performance-monitoring\.venv
.\performance-monitoring\.venv\Scripts\python.exe -m pip install -r performance-monitoring\requirements.txt
```

Set environment variables for a test account (never hardcoded):

```powershell
$env:SMARTSHELF_TARGET_HOST = "https://YOUR-BACKEND-URL.onrender.com"
# Optional when target requires authentication:
$env:SMARTSHELF_TEST_EMAIL = "perf-test@example.com"
$env:SMARTSHELF_TEST_PASSWORD = "<dedicated-test-password>"
```

---

## Running Concurrent User Scalability Tests

Start low and inspect latency/error rates before moving upward. Never run aggressive 250–500 user stress tests against production Render free/starter instances without explicit approval.

```powershell
# 10 concurrent users (warm baseline)
.\performance-monitoring\.venv\Scripts\locust.exe -f performance-monitoring\locust\locustfile.py `
  --host=$env:SMARTSHELF_TARGET_HOST --users 10 --spawn-rate 2 --run-time 2m --headless `
  --csv=performance-monitoring\reports\raw_10users

# 25 concurrent users
.\performance-monitoring\.venv\Scripts\locust.exe -f performance-monitoring\locust\locustfile.py `
  --host=$env:SMARTSHELF_TARGET_HOST --users 25 --spawn-rate 5 --run-time 3m --headless `
  --csv=performance-monitoring\reports\raw_25users

# 50 concurrent users
.\performance-monitoring\.venv\Scripts\locust.exe -f performance-monitoring\locust\locustfile.py `
  --host=$env:SMARTSHELF_TARGET_HOST --users 50 --spawn-rate 5 --run-time 5m --headless `
  --csv=performance-monitoring\reports\raw_50users

# 100 / 250 / 500 concurrent users (staging / approved capacity testing only)
# Replace --users and --spawn-rate proportionally (e.g. 100/10, 250/20, 500/25).
```

---

## Generating CSV, HTML, Markdown & PDF Performance Reports

```powershell
.\performance-monitoring\.venv\Scripts\python.exe performance-monitoring\scripts\generate_report.py `
  --target "$env:SMARTSHELF_TARGET_HOST" `
  --out-dir performance-monitoring\reports `
  --run "users=10,spawn_rate=2,duration=2m,csv_prefix=performance-monitoring/reports/raw_10users" `
  --run "users=25,spawn_rate=5,duration=3m,csv_prefix=performance-monitoring/reports/raw_25users"
```

Generated files inside `performance-monitoring/reports/`:
- `performance_summary.csv`
- `performance_report.html`
- `performance_report.md`
- `performance_report.pdf`

---

## Unavailable Metrics (Zero-Modification Policy)

- **Remote Render Container CPU & Memory Metrics:** **Unavailable** through Prometheus without adding an application `/metrics` instrumentation endpoint or modifying the Render service. Check Render's built-in Metrics tab for container CPU/RAM alongside these Locust + Prometheus latency/throughput numbers. No synthetic CPU/RAM data is displayed.
