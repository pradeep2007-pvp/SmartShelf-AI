# SmartShelf AI – Performance Testing Report Template

- **Project Name:** SmartShelf AI
- **Test Date and Time (UTC):** `<ACTUAL_TIMESTAMP>`
- **Target Environment:** `<TARGET_BACKEND_URL>`
- **Concurrent Users:** `<USERS>`
- **Spawn Rate:** `<SPAWN_RATE>/s`
- **Test Duration:** `<DURATION>`
- **Total Requests:** `<TOTAL_REQUESTS>`
- **Successful Requests:** `<SUCCESSFUL_REQUESTS>`
- **Failed Requests:** `<FAILED_REQUESTS>`
- **Requests per Second:** `<RPS>`
- **Average Response Time:** `<AVG_MS>`
- **P50 Response Time:** `<P50_MS>`
- **P90 Response Time:** `<P90_MS>`
- **P95 Response Time:** `<P95_MS>`
- **P99 Response Time:** `<P99_MS>`
- **Minimum Response Time:** `<MIN_MS>`
- **Maximum Response Time:** `<MAX_MS>`
- **Failure Percentage:** `<FAILURE_PCT>`

## Scalability Comparison Table

| Concurrent Users | Requests/sec | Average Response Time | P95 Latency | Failure Rate |
|---|---|---|---|---|
| 10 | Not Tested | Not Tested | Not Tested | Not Tested |
| 25 | Not Tested | Not Tested | Not Tested | Not Tested |
| 50 | Not Tested | Not Tested | Not Tested | Not Tested |
| 100 | Not Tested | Not Tested | Not Tested | Not Tested |
| 250 | Not Tested | Not Tested | Not Tested | Not Tested |
| 500 | Not Tested | Not Tested | Not Tested | Not Tested |

## Slowest API Endpoints

Run `python scripts/generate_report.py` after headless Locust execution to populate actual values into `performance_summary.csv`, `performance_report.html`, `performance_report.md`, and `performance_report.pdf`.
