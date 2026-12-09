# SmartShelf AI – Performance Testing Report

- **Project Name:** SmartShelf AI
- **Test Date and Time (UTC):** 2026-12-09 06:11:33 UTC
- **Target Environment:** `http://127.0.0.1:8015`
- **Concurrent Users:** 25
- **Spawn Rate:** 10.0/s
- **Test Duration:** 10s
- **Total Requests:** 1684
- **Successful Requests:** 1684
- **Failed Requests:** 0
- **Requests per Second:** 163.86
- **Average Response Time:** 43.5 ms
- **P50 Response Time:** 32.0 ms
- **P90 Response Time:** 85.0 ms
- **P95 Response Time:** 110.0 ms
- **P99 Response Time:** 300.0 ms
- **Minimum Response Time:** 3.6 ms
- **Maximum Response Time:** 381.4 ms
- **Failure Percentage:** 0.00%

## Scalability Comparison

| Concurrent Users | Requests/sec | Average Response Time | P95 Latency | Failure Rate |
|---|---|---|---|---|
| 10 | 83.62 | 15.5 ms | 32.0 ms | 0.00% |
| 25 | 163.86 | 43.5 ms | 110.0 ms | 0.00% |
| 50 | Not Tested | Not Tested | Not Tested | Not Tested |
| 100 | Not Tested | Not Tested | Not Tested | Not Tested |
| 250 | Not Tested | Not Tested | Not Tested | Not Tested |
| 500 | Not Tested | Not Tested | Not Tested | Not Tested |

## Slowest API Endpoints

| Endpoint | Requests | Failures | Avg (ms) | P95 (ms) | P99 (ms) | Max (ms) | Failure % |
|---|---|---|---|---|---|---|---|
| `GET /expiry/summary` | 90 | 0 | 59.9 | 300.0 | 380.0 | 381.4 | 0.00% |
| `GET /api/db/tables` | 26 | 0 | 90.4 | 170.0 | 350.0 | 350.2 | 0.00% |
| `GET /api/workflow/status` | 110 | 0 | 83.1 | 140.0 | 210.0 | 287.2 | 0.00% |
| `GET /health` | 67 | 0 | 58.5 | 140.0 | 360.0 | 363.2 | 0.00% |
| `GET /api/products/[id]` | 60 | 0 | 38.6 | 120.0 | 150.0 | 152.8 | 0.00% |
| `GET /api/products` | 169 | 0 | 36.0 | 100.0 | 320.0 | 379.9 | 0.00% |
| `GET /api/products?search=[query]` | 67 | 0 | 47.7 | 100.0 | 330.0 | 333.7 | 0.00% |
| `GET /api/suppliers` | 51 | 0 | 41.1 | 100.0 | 170.0 | 170.9 | 0.00% |
| `GET /api/sales/summary` | 113 | 0 | 48.2 | 96.0 | 320.0 | 329.9 | 0.00% |
| `GET /api/products/[id]/batches` | 60 | 0 | 38.0 | 92.0 | 99.0 | 99.8 | 0.00% |

## Performance Analysis
- Executed 2 actual load test run(s). Largest tested load: 25 concurrent users handled 1684 requests (163.86 req/s) with 0.00% failures.
- Measured end-to-end latency at 25 users: avg=43.5ms, P50=32.0ms, P90=85.0ms, P95=110.0ms, P99=300.0ms.
- Scaling from 10 to 25 users changed throughput from 83.62 to 163.86 req/s and P95 latency from 32.0ms to 110.0ms.

## Identified Bottlenecks
- Highest latency endpoint observed was GET /expiry/summary (P95=300.0ms, Max=381.4ms); no severe errors observed under tested load.

## Recommendations
- Re-run scalability steps sequentially (25 -> 50 -> 100 -> 250 users) against staging/off-peak hours before high concurrency stress.
- Keep read-heavy dashboard queries cached client-side and index high-traffic filter columns in Turso/SQLite where P95 > 500ms.
- Unavailable infrastructure note: Remote Render container CPU & memory cannot be scraped externally under zero-modification policy; review Render service metrics directly in the Render Dashboard alongside these Locust/Prometheus results.
