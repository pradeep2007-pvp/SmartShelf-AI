"""
SmartShelf AI – Non-Destructive Read-Only Load Testing Suite (Locust + Prometheus Exporter).

Strictly performs read-only endpoint measurements against an existing SmartShelf AI FastAPI
backend without modifying application code, creating/editing/deleting inventory records,
or triggering external paid AI/LLM workflows.

Environment Variables:
    SMARTSHELF_TARGET_HOST     Default host if --host is omitted (optional)
    SMARTSHELF_TEST_EMAIL      Dedicated test account email when REQUIRE_AUTH=true
    SMARTSHELF_TEST_PASSWORD   Dedicated test account password when REQUIRE_AUTH=true
    SMARTSHELF_ACCESS_TOKEN    Optional pre-issued bearer token (skips /api/auth/login)
    LOCUST_METRICS_PORT        Prometheus metrics HTTP port (default: 9646)
    LOCUST_TEST_LABEL          Test run tag exposed in Prometheus metrics (default: baseline)
    SMARTSHELF_WAIT_MIN_SEC    Minimum wait time between tasks in seconds (default: 0.5)
    SMARTSHELF_WAIT_MAX_SEC    Maximum wait time between tasks in seconds (default: 2.0)
"""

from __future__ import annotations

import logging
import os
import random
import threading
import time
from typing import Any

from locust import HttpUser, between, events, task
from locust.runners import MasterRunner, LocalRunner, WorkerRunner
from prometheus_client import Counter, Gauge, Histogram, start_http_server

logger = logging.getLogger("smartshelf.locust")

# ---------------------------------------------------------------------------
# Prometheus Metrics Definitions (Exported on :9646 /metrics)
# ---------------------------------------------------------------------------

LATENCY_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0)

PROM_REQUESTS_TOTAL = Counter(
    "smartshelf_locust_requests_total",
    "Total HTTP requests executed by Locust labeled by method, endpoint, and HTTP status code",
    ("method", "endpoint", "status_code"),
)
PROM_FAILURES_TOTAL = Counter(
    "smartshelf_locust_request_failures_total",
    "Total failed HTTP requests executed by Locust labeled by method, endpoint, and error type",
    ("method", "endpoint", "error_type"),
)
PROM_REQUEST_DURATION = Histogram(
    "smartshelf_locust_request_duration_seconds",
    "HTTP request latency distribution in seconds",
    ("method", "endpoint"),
    buckets=LATENCY_BUCKETS,
)

PROM_USERS = Gauge("smartshelf_locust_users", "Active virtual users currently running")
PROM_RPS = Gauge("smartshelf_locust_requests_per_second", "Current aggregated requests per second")
PROM_FAIL_RATIO = Gauge("smartshelf_locust_fail_ratio", "Current aggregated failure ratio (0.0 to 1.0)")
PROM_TOTAL_REQUESTS_GAUGE = Gauge("smartshelf_locust_total_requests", "Aggregated total requests in current test run")
PROM_TOTAL_FAILURES_GAUGE = Gauge("smartshelf_locust_total_failures", "Aggregated total failures in current test run")

PROM_RT_AVG_MS = Gauge("smartshelf_locust_response_time_avg_ms", "Average response time in ms", ("endpoint",))
PROM_RT_MIN_MS = Gauge("smartshelf_locust_response_time_min_ms", "Minimum response time in ms", ("endpoint",))
PROM_RT_MAX_MS = Gauge("smartshelf_locust_response_time_max_ms", "Maximum response time in ms", ("endpoint",))
PROM_RT_P50_MS = Gauge("smartshelf_locust_response_time_p50_ms", "Median (P50) response time in ms", ("endpoint",))
PROM_RT_P90_MS = Gauge("smartshelf_locust_response_time_p90_ms", "P90 response time in ms", ("endpoint",))
PROM_RT_P95_MS = Gauge("smartshelf_locust_response_time_p95_ms", "P95 response time in ms", ("endpoint",))
PROM_RT_P99_MS = Gauge("smartshelf_locust_response_time_p99_ms", "P99 response time in ms", ("endpoint",))

PROM_ENDPOINT_RPS = Gauge("smartshelf_locust_endpoint_rps", "Current RPS per endpoint", ("endpoint",))
PROM_ENDPOINT_REQUESTS = Gauge("smartshelf_locust_endpoint_requests_total", "Current run request count per endpoint", ("endpoint",))
PROM_ENDPOINT_FAILURES = Gauge("smartshelf_locust_endpoint_failures_total", "Current run failure count per endpoint", ("endpoint",))

PROM_TARGET_INFO = Gauge(
    "smartshelf_locust_target_info",
    "Static metadata about the active SmartShelf AI load test run",
    ("target_host", "test_label"),
)

_EXPORTER_STARTED = False
_STATS_STOP_EVENT = threading.Event()
_STATS_THREAD: threading.Thread | None = None


def _start_prometheus_exporter_if_needed(environment: Any) -> None:
    global _EXPORTER_STARTED
    if isinstance(environment.runner, WorkerRunner):
        return
    if _EXPORTER_STARTED:
        return

    metrics_port = int(os.getenv("LOCUST_METRICS_PORT", "9646"))
    try:
        start_http_server(metrics_port)
        _EXPORTER_STARTED = True
        logger.info("Locust Prometheus exporter listening on :%d/metrics", metrics_port)
    except OSError as exc:
        logger.warning("Could not bind Prometheus metrics port %d: %s", metrics_port, exc)


def _sync_locust_stats_to_prometheus(environment: Any) -> None:
    stats = environment.stats
    runner = environment.runner
    if runner is not None:
        PROM_USERS.set(getattr(runner, "user_count", 0) or 0)

    total = stats.total
    PROM_RPS.set(float(total.current_rps or 0.0))
    PROM_FAIL_RATIO.set(float(total.fail_ratio or 0.0))
    PROM_TOTAL_REQUESTS_GAUGE.set(int(total.num_requests or 0))
    PROM_TOTAL_FAILURES_GAUGE.set(int(total.num_failures or 0))

    entries = [("ALL", total)]
    for (_name, _method), entry in list(stats.entries.items()):
        entries.append((f"{entry.method} {entry.name}", entry))

    for label, entry in entries:
        PROM_RT_AVG_MS.labels(endpoint=label).set(float(entry.avg_response_time or 0.0))
        PROM_RT_MIN_MS.labels(endpoint=label).set(float(entry.min_response_time or 0.0))
        PROM_RT_MAX_MS.labels(endpoint=label).set(float(entry.max_response_time or 0.0))
        PROM_RT_P50_MS.labels(endpoint=label).set(float(entry.get_response_time_percentile(0.50) or 0.0))
        PROM_RT_P90_MS.labels(endpoint=label).set(float(entry.get_response_time_percentile(0.90) or 0.0))
        PROM_RT_P95_MS.labels(endpoint=label).set(float(entry.get_response_time_percentile(0.95) or 0.0))
        PROM_RT_P99_MS.labels(endpoint=label).set(float(entry.get_response_time_percentile(0.99) or 0.0))
        PROM_ENDPOINT_RPS.labels(endpoint=label).set(float(entry.current_rps or 0.0))
        PROM_ENDPOINT_REQUESTS.labels(endpoint=label).set(int(entry.num_requests or 0))
        PROM_ENDPOINT_FAILURES.labels(endpoint=label).set(int(entry.num_failures or 0))


def _stats_loop(environment: Any) -> None:
    while not _STATS_STOP_EVENT.is_set():
        try:
            _sync_locust_stats_to_prometheus(environment)
        except Exception as exc:
            logger.debug("Stats sync warning: %s", exc)
        _STATS_STOP_EVENT.wait(1.0)


@events.init.add_listener
def on_locust_init(environment: Any, **_kwargs: Any) -> None:
    _start_prometheus_exporter_if_needed(environment)


@events.test_start.add_listener
def on_test_start(environment: Any, **_kwargs: Any) -> None:
    global _STATS_THREAD
    if isinstance(environment.runner, WorkerRunner):
        return
    target_host = str(getattr(environment, "host", None) or os.getenv("SMARTSHELF_TARGET_HOST", "unknown"))
    test_label = os.getenv("LOCUST_TEST_LABEL", "baseline").strip() or "baseline"
    PROM_TARGET_INFO.labels(target_host=target_host, test_label=test_label).set(1)

    _STATS_STOP_EVENT.clear()
    if _STATS_THREAD is None or not _STATS_THREAD.is_alive():
        _STATS_THREAD = threading.Thread(target=_stats_loop, args=(environment,), daemon=True, name="locust-prom-sync")
        _STATS_THREAD.start()


@events.test_stop.add_listener
def on_test_stop(environment: Any, **_kwargs: Any) -> None:
    if isinstance(environment.runner, WorkerRunner):
        return
    try:
        _sync_locust_stats_to_prometheus(environment)
    except Exception:
        pass
    PROM_USERS.set(0)
    _STATS_STOP_EVENT.set()


@events.request.add_listener
def on_request(
    request_type: str,
    name: str,
    response_time: float,
    response_length: int,
    response: Any = None,
    context: Any = None,
    exception: BaseException | None = None,
    **_kwargs: Any,
) -> None:
    status_code = str(getattr(response, "status_code", 0) or (0 if exception else 200))
    endpoint_label = f"{request_type} {name}"
    PROM_REQUESTS_TOTAL.labels(
        method=request_type,
        endpoint=endpoint_label,
        status_code=status_code,
    ).inc()
    PROM_REQUEST_DURATION.labels(
        method=request_type,
        endpoint=endpoint_label,
    ).observe(max(0.0, float(response_time) / 1000.0))

    if exception is not None:
        err_type = type(exception).__name__
        if status_code != "0":
            err_type = f"HTTP_{status_code}"
        PROM_FAILURES_TOTAL.labels(
            method=request_type,
            endpoint=endpoint_label,
            error_type=err_type,
        ).inc()


# ---------------------------------------------------------------------------
# SmartShelf AI Read-Only Virtual User Scenarios
# ---------------------------------------------------------------------------

class SmartShelfReadOnlyUser(HttpUser):
    """
    Simulates realistic read-only SmartShelf AI manager/dashboard traffic:
    health probes, product browsing/search, inventory & batch checks,
    supplier listing, dashboard revenue statistics, and expiry alert views.
    """

    wait_time = between(
        float(os.getenv("SMARTSHELF_WAIT_MIN_SEC", "0.5")),
        float(os.getenv("SMARTSHELF_WAIT_MAX_SEC", "2.0")),
    )

    def _apply_env_defaults(self) -> None:
        if not self.host:
            env_host = os.getenv("SMARTSHELF_TARGET_HOST", "").strip().rstrip("/")
            if env_host:
                self.host = env_host

    def on_start(self) -> None:
        self._apply_env_defaults()
        self._auth_headers: dict[str, str] = {}
        self._known_product_ids: list[int] = []
        self._search_terms: list[str] = ["milk", "bread", "dairy", "bakery", "juice"]

        preset_token = os.getenv("SMARTSHELF_ACCESS_TOKEN", "").strip()
        if preset_token:
            self._auth_headers["Authorization"] = f"Bearer {preset_token}"
            return

        test_email = os.getenv("SMARTSHELF_TEST_EMAIL", "").strip()
        test_password = os.getenv("SMARTSHELF_TEST_PASSWORD", "")
        if test_email and test_password:
            with self.client.post(
                "/api/auth/login",
                json={"email": test_email, "password": test_password},
                name="/api/auth/login",
                catch_response=True,
            ) as resp:
                if resp.status_code == 200:
                    try:
                        token = resp.json().get("access_token")
                    except Exception:
                        token = None
                    if token:
                        self._auth_headers["Authorization"] = f"Bearer {token}"
                        resp.success()
                    else:
                        resp.failure("Missing access_token in login response")
                else:
                    resp.failure(f"Test login failed with HTTP {resp.status_code}")

    def _safe_get(self, path: str, *, name: str) -> Any:
        return self.client.get(
            path,
            headers=self._auth_headers,
            name=name,
            timeout=30,
        )

    @task(3)
    def check_health(self) -> None:
        self._safe_get("/health", name="/health")

    @task(2)
    def check_auth_config(self) -> None:
        self._safe_get("/api/auth/config", name="/api/auth/config")
        if self._auth_headers:
            self._safe_get("/api/auth/me", name="/api/auth/me")

    @task(6)
    def list_products(self) -> None:
        resp = self._safe_get("/api/products", name="/api/products")
        if resp.status_code == 200:
            try:
                items = resp.json()
                if isinstance(items, list) and items:
                    self._known_product_ids = [
                        int(p["id"]) for p in items[:25] if isinstance(p, dict) and p.get("id")
                    ]
                    discovered_terms = [
                        str(p.get("name", "")).split()[0]
                        for p in items[:10]
                        if isinstance(p, dict) and str(p.get("name", "")).strip()
                    ]
                    if discovered_terms:
                        self._search_terms = discovered_terms
            except Exception:
                pass

    @task(3)
    def search_products(self) -> None:
        term = random.choice(self._search_terms)
        self._safe_get(f"/api/products?search={term}", name="/api/products?search=[query]")

    @task(3)
    def get_product_details_and_batches(self) -> None:
        if not self._known_product_ids:
            self.list_products()
            return
        pid = random.choice(self._known_product_ids)
        self._safe_get(f"/api/products/{pid}", name="/api/products/[id]")
        self._safe_get(f"/api/products/{pid}/batches", name="/api/products/[id]/batches")

    @task(4)
    def retrieve_inventory_and_batches(self) -> None:
        self._safe_get("/api/stock/inventory", name="/api/stock/inventory")
        self._safe_get("/api/stock/low-stock", name="/api/stock/low-stock")
        self._safe_get("/api/batches", name="/api/batches")

    @task(2)
    def list_suppliers(self) -> None:
        self._safe_get("/api/suppliers", name="/api/suppliers")

    @task(4)
    def dashboard_statistics(self) -> None:
        self._safe_get("/api/sales/summary", name="/api/sales/summary")
        self._safe_get("/api/sales/product-summary", name="/api/sales/product-summary")
        self._safe_get("/api/workflow/status?limit=5", name="/api/workflow/status")
        self._safe_get("/api/recipes/dashboard?expiry_window_days=3", name="/api/recipes/dashboard")

    @task(4)
    def retrieve_expiry_alerts_and_summaries(self) -> None:
        self._safe_get("/expiry/summary", name="/expiry/summary")
        self._safe_get("/expiry/upcoming?days=7", name="/expiry/upcoming")
        self._safe_get("/expiry/alerts?include_archived=false", name="/expiry/alerts")
        self._safe_get("/api/alerts/summaries?limit=14", name="/api/alerts/summaries")

    @task(1)
    def inspect_db_tables(self) -> None:
        self._safe_get("/api/db/tables", name="/api/db/tables")
