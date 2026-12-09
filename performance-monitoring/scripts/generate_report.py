"""
Generates CSV, HTML, Markdown, and PDF performance testing reports from actual Locust CSV results
(and optionally queries live Prometheus for verification metadata).

Never fabricates metrics: any unexecuted scalability tier (10, 25, 50, 100, 250, 500 users) is
explicitly marked "Not Tested".
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import html
import json
from pathlib import Path
from typing import Any

from fpdf import FPDF
import requests

STANDARD_TIERS = (10, 25, 50, 100, 250, 500)


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "" or str(val).strip().upper() == "N/A":
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or val == "" or str(val).strip().upper() == "N/A":
            return default
        return int(float(val))
    except (TypeError, ValueError):
        return default


def parse_run_spec(spec: str) -> dict[str, Any]:
    """Parses `--run users=10,spawn_rate=2,duration=15s,csv_prefix=reports/raw_10`."""
    parts: dict[str, str] = {}
    for item in spec.split(","):
        if "=" not in item:
            raise ValueError(f"Invalid --run segment '{item}'. Expected key=value.")
        k, v = item.split("=", 1)
        parts[k.strip()] = v.strip()

    for req_key in ("users", "spawn_rate", "duration", "csv_prefix"):
        if req_key not in parts:
            raise ValueError(f"Missing '{req_key}' in --run spec: {spec}")

    return {
        "users": int(parts["users"]),
        "spawn_rate": float(parts["spawn_rate"]),
        "duration": parts["duration"],
        "csv_prefix": Path(parts["csv_prefix"]),
    }


def load_locust_stats(csv_prefix: Path) -> dict[str, Any]:
    stats_path = Path(f"{csv_prefix}_stats.csv")
    if not stats_path.exists():
        raise FileNotFoundError(f"Locust stats CSV not found: {stats_path}")

    aggregated: dict[str, Any] | None = None
    endpoints: list[dict[str, Any]] = []

    with stats_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            name = (row.get("Name") or "").strip()
            method = (row.get("Type") or "").strip()
            record = {
                "method": method or "ALL",
                "endpoint": name,
                "requests": _safe_int(row.get("Request Count")),
                "failures": _safe_int(row.get("Failure Count")),
                "median_ms": _safe_float(row.get("Median Response Time")),
                "avg_ms": _safe_float(row.get("Average Response Time")),
                "min_ms": _safe_float(row.get("Min Response Time")),
                "max_ms": _safe_float(row.get("Max Response Time")),
                "rps": _safe_float(row.get("Requests/s")),
                "p50_ms": _safe_float(row.get("50%")),
                "p90_ms": _safe_float(row.get("90%")),
                "p95_ms": _safe_float(row.get("95%")),
                "p99_ms": _safe_float(row.get("99%")),
            }
            record["success_requests"] = max(0, record["requests"] - record["failures"])
            record["failure_pct"] = (
                round((record["failures"] / record["requests"]) * 100.0, 2)
                if record["requests"] > 0
                else 0.0
            )
            if name == "Aggregated" and not method:
                aggregated = record
            else:
                endpoints.append(record)

    if aggregated is None:
        raise ValueError(f"No 'Aggregated' summary row found in {stats_path}")

    endpoints.sort(key=lambda e: e["p95_ms"], reverse=True)
    return {
        "stats_file": str(stats_path),
        "aggregated": aggregated,
        "endpoints": endpoints,
    }


def query_prometheus_optional(prom_url: str | None) -> dict[str, Any]:
    if not prom_url:
        return {"connected": False, "url": None, "metrics": {}}
    base = prom_url.rstrip("/")
    queries = {
        "locust_total_requests": "smartshelf_locust_total_requests",
        "locust_total_failures": "smartshelf_locust_total_failures",
        "locust_p95_ms": 'smartshelf_locust_response_time_p95_ms{endpoint="ALL"}',
        "blackbox_targets_up": "count(probe_success == 1)",
    }
    captured: dict[str, Any] = {}
    try:
        for key, expr in queries.items():
            resp = requests.get(f"{base}/api/v1/query", params={"query": expr}, timeout=4)
            if resp.status_code == 200:
                payload = resp.json()
                results = payload.get("data", {}).get("result", [])
                if results:
                    captured[key] = _safe_float(results[0]["value"][1])
        return {"connected": True, "url": base, "metrics": captured}
    except Exception as exc:
        return {"connected": False, "url": base, "error": str(exc), "metrics": {}}


def build_analysis(runs: list[dict[str, Any]], slowest: list[dict[str, Any]]) -> tuple[list[str], list[str], list[str]]:
    findings: list[str] = []
    bottlenecks: list[str] = []
    recommendations: list[str] = []

    if not runs:
        return (["No load test runs provided."], ["None observed."], ["Execute baseline 10-user test first."])

    latest = runs[-1]
    agg = latest["aggregated"]
    findings.append(
        f"Executed {len(runs)} actual load test run(s). Largest tested load: {latest['users']} concurrent users "
        f"handled {agg['requests']} requests ({agg['rps']:.2f} req/s) with {agg['failure_pct']:.2f}% failures."
    )
    findings.append(
        f"Measured end-to-end latency at {latest['users']} users: avg={agg['avg_ms']:.1f}ms, "
        f"P50={agg['p50_ms']:.1f}ms, P90={agg['p90_ms']:.1f}ms, P95={agg['p95_ms']:.1f}ms, P99={agg['p99_ms']:.1f}ms."
    )

    if len(runs) >= 2:
        first, last = runs[0], runs[-1]
        findings.append(
            f"Scaling from {first['users']} to {last['users']} users changed throughput from "
            f"{first['aggregated']['rps']:.2f} to {last['aggregated']['rps']:.2f} req/s and "
            f"P95 latency from {first['aggregated']['p95_ms']:.1f}ms to {last['aggregated']['p95_ms']:.1f}ms."
        )

    for ep in slowest[:3]:
        if ep["p95_ms"] >= 500 or ep["failure_pct"] > 0:
            bottlenecks.append(
                f"{ep['method']} {ep['endpoint']}: P95={ep['p95_ms']:.1f}ms, Max={ep['max_ms']:.1f}ms, Failure={ep['failure_pct']:.2f}%."
            )
    if not bottlenecks and slowest:
        top = slowest[0]
        bottlenecks.append(
            f"Highest latency endpoint observed was {top['method']} {top['endpoint']} (P95={top['p95_ms']:.1f}ms, Max={top['max_ms']:.1f}ms); no severe errors observed under tested load."
        )

    recommendations.append(
        "Re-run scalability steps sequentially (25 -> 50 -> 100 -> 250 users) against staging/off-peak hours before high concurrency stress."
    )
    recommendations.append(
        "Keep read-heavy dashboard queries cached client-side and index high-traffic filter columns in Turso/SQLite where P95 > 500ms."
    )
    recommendations.append(
        "Unavailable infrastructure note: Remote Render container CPU & memory cannot be scraped externally under zero-modification policy; review Render service metrics directly in the Render Dashboard alongside these Locust/Prometheus results."
    )
    return findings, bottlenecks, recommendations


def write_outputs(
    *,
    out_dir: Path,
    target_env: str,
    generated_at: str,
    runs: list[dict[str, Any]],
    prom_info: dict[str, Any],
) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    primary = runs[-1]
    agg = primary["aggregated"]
    slowest = primary["endpoints"][:10]
    findings, bottlenecks, recommendations = build_analysis(runs, slowest)

    by_users = {r["users"]: r for r in runs}
    comparison_rows: list[dict[str, str]] = []
    for tier in STANDARD_TIERS:
        if tier in by_users:
            r = by_users[tier]
            a = r["aggregated"]
            comparison_rows.append(
                {
                    "users": str(tier),
                    "rps": f"{a['rps']:.2f}",
                    "avg_ms": f"{a['avg_ms']:.1f} ms",
                    "p95_ms": f"{a['p95_ms']:.1f} ms",
                    "failure_rate": f"{a['failure_pct']:.2f}%",
                }
            )
        else:
            comparison_rows.append(
                {
                    "users": str(tier),
                    "rps": "Not Tested",
                    "avg_ms": "Not Tested",
                    "p95_ms": "Not Tested",
                    "failure_rate": "Not Tested",
                }
            )

    # 1. Summary & Comparison CSV
    summary_csv_path = out_dir / "performance_summary.csv"
    with summary_csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Project", "SmartShelf AI"])
        w.writerow(["Generated At (UTC)", generated_at])
        w.writerow(["Target Environment", target_env])
        w.writerow(["Primary Concurrent Users", primary["users"]])
        w.writerow(["Spawn Rate", primary["spawn_rate"]])
        w.writerow(["Test Duration", primary["duration"]])
        w.writerow(["Total Requests", agg["requests"]])
        w.writerow(["Successful Requests", agg["success_requests"]])
        w.writerow(["Failed Requests", agg["failures"]])
        w.writerow(["Requests/sec", f"{agg['rps']:.2f}"])
        w.writerow(["Average Response Time (ms)", f"{agg['avg_ms']:.2f}"])
        w.writerow(["P50 Response Time (ms)", f"{agg['p50_ms']:.2f}"])
        w.writerow(["P90 Response Time (ms)", f"{agg['p90_ms']:.2f}"])
        w.writerow(["P95 Response Time (ms)", f"{agg['p95_ms']:.2f}"])
        w.writerow(["P99 Response Time (ms)", f"{agg['p99_ms']:.2f}"])
        w.writerow(["Minimum Response Time (ms)", f"{agg['min_ms']:.2f}"])
        w.writerow(["Maximum Response Time (ms)", f"{agg['max_ms']:.2f}"])
        w.writerow(["Failure Percentage", f"{agg['failure_pct']:.2f}%"])
        w.writerow([])
        w.writerow(["Concurrent Users", "Requests/sec", "Average Response Time", "P95 Latency", "Failure Rate"])
        for row in comparison_rows:
            w.writerow([row["users"], row["rps"], row["avg_ms"], row["p95_ms"], row["failure_rate"]])
        w.writerow([])
        w.writerow(["Slowest Endpoints", "Method", "Requests", "Failures", "Avg (ms)", "P95 (ms)", "P99 (ms)", "Max (ms)", "Failure %"])
        for ep in slowest:
            w.writerow([
                ep["endpoint"],
                ep["method"],
                ep["requests"],
                ep["failures"],
                f"{ep['avg_ms']:.1f}",
                f"{ep['p95_ms']:.1f}",
                f"{ep['p99_ms']:.1f}",
                f"{ep['max_ms']:.1f}",
                f"{ep['failure_pct']:.2f}%",
            ])

    # 2. HTML Report
    html_path = out_dir / "performance_report.html"
    comp_html = "".join(
        f"<tr><td>{r['users']}</td><td>{r['rps']}</td><td>{r['avg_ms']}</td><td>{r['p95_ms']}</td><td>{r['failure_rate']}</td></tr>"
        for r in comparison_rows
    )
    ep_html = "".join(
        f"<tr><td><code>{html.escape(ep['method'])} {html.escape(ep['endpoint'])}</code></td>"
        f"<td>{ep['requests']}</td><td>{ep['failures']}</td><td>{ep['avg_ms']:.1f} ms</td>"
        f"<td>{ep['p95_ms']:.1f} ms</td><td>{ep['p99_ms']:.1f} ms</td><td>{ep['max_ms']:.1f} ms</td>"
        f"<td>{ep['failure_pct']:.2f}%</td></tr>"
        for ep in slowest
    )
    prom_status_html = (
        f"Connected ({html.escape(str(prom_info.get('url')))}) — Captured metrics: {html.escape(json.dumps(prom_info.get('metrics', {})))}"
        if prom_info.get("connected")
        else "Not scraped live during report script (generated directly from Locust CSV outputs)"
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>SmartShelf AI – Performance Testing Report</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; margin: 32px; color: #0f172a; background: #f8fafc; }}
    .card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px; margin-bottom: 20px; }}
    h1 {{ margin: 0 0 6px 0; font-size: 24px; }}
    h2 {{ margin: 0 0 12px 0; font-size: 16px; color: #1e293b; border-bottom: 1px solid #e2e8f0; padding-bottom: 6px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }}
    .kpi {{ background: #f1f5f9; border-radius: 8px; padding: 12px; }}
    .kpi-label {{ font-size: 11px; color: #475569; text-transform: uppercase; }}
    .kpi-val {{ font-size: 18px; font-weight: 700; margin-top: 4px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ border-bottom: 1px solid #e2e8f0; padding: 8px 10px; text-align: left; }}
    th {{ background: #f8fafc; color: #334155; }}
    .note {{ background: #fffbeb; border: 1px solid #fcd34d; border-radius: 8px; padding: 12px; font-size: 13px; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>SmartShelf AI – Performance Testing Report</h1>
    <p><strong>Test Date (UTC):</strong> {html.escape(generated_at)} &nbsp;|&nbsp;
       <strong>Target Environment:</strong> {html.escape(target_env)} &nbsp;|&nbsp;
       <strong>Primary Run:</strong> {primary['users']} concurrent users, spawn rate {primary['spawn_rate']}/s, duration {html.escape(primary['duration'])}</p>
    <p><strong>Prometheus Verification:</strong> {prom_status_html}</p>
  </div>

  <div class="card">
    <h2>Overall Summary Metrics ({primary['users']} Concurrent Users)</h2>
    <div class="grid">
      <div class="kpi"><div class="kpi-label">Total Requests</div><div class="kpi-val">{agg['requests']}</div></div>
      <div class="kpi"><div class="kpi-label">Successful Requests</div><div class="kpi-val">{agg['success_requests']}</div></div>
      <div class="kpi"><div class="kpi-label">Failed Requests</div><div class="kpi-val">{agg['failures']} ({agg['failure_pct']:.2f}%)</div></div>
      <div class="kpi"><div class="kpi-label">Requests / sec</div><div class="kpi-val">{agg['rps']:.2f}</div></div>
      <div class="kpi"><div class="kpi-label">Average Latency</div><div class="kpi-val">{agg['avg_ms']:.1f} ms</div></div>
      <div class="kpi"><div class="kpi-label">P50 (Median)</div><div class="kpi-val">{agg['p50_ms']:.1f} ms</div></div>
      <div class="kpi"><div class="kpi-label">P90 Latency</div><div class="kpi-val">{agg['p90_ms']:.1f} ms</div></div>
      <div class="kpi"><div class="kpi-label">P95 Latency</div><div class="kpi-val">{agg['p95_ms']:.1f} ms</div></div>
      <div class="kpi"><div class="kpi-label">P99 Latency</div><div class="kpi-val">{agg['p99_ms']:.1f} ms</div></div>
      <div class="kpi"><div class="kpi-label">Min / Max Latency</div><div class="kpi-val">{agg['min_ms']:.1f} / {agg['max_ms']:.1f} ms</div></div>
    </div>
  </div>

  <div class="card">
    <h2>Scalability Comparison Table</h2>
    <table>
      <thead><tr><th>Concurrent Users</th><th>Requests/sec</th><th>Average Response Time</th><th>P95 Latency</th><th>Failure Rate</th></tr></thead>
      <tbody>{comp_html}</tbody>
    </table>
  </div>

  <div class="card">
    <h2>Slowest API Endpoints (Sorted by P95 Latency)</h2>
    <table>
      <thead><tr><th>Endpoint</th><th>Requests</th><th>Failures</th><th>Avg</th><th>P95</th><th>P99</th><th>Max</th><th>Failure %</th></tr></thead>
      <tbody>{ep_html}</tbody>
    </table>
  </div>

  <div class="card">
    <h2>Performance Analysis, Bottlenecks &amp; Recommendations</h2>
    <h3>Analysis</h3><ul>{''.join(f'<li>{html.escape(x)}</li>' for x in findings)}</ul>
    <h3>Identified Bottlenecks</h3><ul>{''.join(f'<li>{html.escape(x)}</li>' for x in bottlenecks)}</ul>
    <h3>Recommendations</h3><ul>{''.join(f'<li>{html.escape(x)}</li>' for x in recommendations)}</ul>
    <div class="note">
      <strong>Unavailable Metrics (Zero Application Modification Policy):</strong> Render backend container CPU and memory metrics are unavailable externally without instrumenting the application or Render container; therefore they are intentionally excluded rather than fabricated.
    </div>
  </div>
</body>
</html>
"""
    html_path.write_text(html_doc, encoding="utf-8")

    # 3. Markdown Report
    md_path = out_dir / "performance_report.md"
    md_lines = [
        "# SmartShelf AI – Performance Testing Report",
        "",
        f"- **Project Name:** SmartShelf AI",
        f"- **Test Date and Time (UTC):** {generated_at}",
        f"- **Target Environment:** `{target_env}`",
        f"- **Concurrent Users:** {primary['users']}",
        f"- **Spawn Rate:** {primary['spawn_rate']}/s",
        f"- **Test Duration:** {primary['duration']}",
        f"- **Total Requests:** {agg['requests']}",
        f"- **Successful Requests:** {agg['success_requests']}",
        f"- **Failed Requests:** {agg['failures']}",
        f"- **Requests per Second:** {agg['rps']:.2f}",
        f"- **Average Response Time:** {agg['avg_ms']:.1f} ms",
        f"- **P50 Response Time:** {agg['p50_ms']:.1f} ms",
        f"- **P90 Response Time:** {agg['p90_ms']:.1f} ms",
        f"- **P95 Response Time:** {agg['p95_ms']:.1f} ms",
        f"- **P99 Response Time:** {agg['p99_ms']:.1f} ms",
        f"- **Minimum Response Time:** {agg['min_ms']:.1f} ms",
        f"- **Maximum Response Time:** {agg['max_ms']:.1f} ms",
        f"- **Failure Percentage:** {agg['failure_pct']:.2f}%",
        "",
        "## Scalability Comparison",
        "",
        "| Concurrent Users | Requests/sec | Average Response Time | P95 Latency | Failure Rate |",
        "|---|---|---|---|---|",
    ]
    for r in comparison_rows:
        md_lines.append(f"| {r['users']} | {r['rps']} | {r['avg_ms']} | {r['p95_ms']} | {r['failure_rate']} |")

    md_lines.extend(["", "## Slowest API Endpoints", "", "| Endpoint | Requests | Failures | Avg (ms) | P95 (ms) | P99 (ms) | Max (ms) | Failure % |", "|---|---|---|---|---|---|---|---|"])
    for ep in slowest:
        md_lines.append(
            f"| `{ep['method']} {ep['endpoint']}` | {ep['requests']} | {ep['failures']} | {ep['avg_ms']:.1f} | {ep['p95_ms']:.1f} | {ep['p99_ms']:.1f} | {ep['max_ms']:.1f} | {ep['failure_pct']:.2f}% |"
        )

    md_lines.extend(["", "## Performance Analysis", *[f"- {x}" for x in findings]])
    md_lines.extend(["", "## Identified Bottlenecks", *[f"- {x}" for x in bottlenecks]])
    md_lines.extend(["", "## Recommendations", *[f"- {x}" for x in recommendations]])
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # 4. PDF Summary Report
    pdf_path = out_dir / "performance_report.pdf"
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 9, "SmartShelf AI - Performance Testing Report", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(
        0,
        5,
        f"Generated: {generated_at} | Target: {target_env}\n"
        f"Run: {primary['users']} users | Spawn: {primary['spawn_rate']}/s | Duration: {primary['duration']}\n"
        f"Requests: {agg['requests']} (Success: {agg['success_requests']}, Failed: {agg['failures']}, Failure: {agg['failure_pct']:.2f}%)\n"
        f"Throughput: {agg['rps']:.2f} req/s | Avg: {agg['avg_ms']:.1f}ms | P50: {agg['p50_ms']:.1f}ms | P90: {agg['p90_ms']:.1f}ms | P95: {agg['p95_ms']:.1f}ms | P99: {agg['p99_ms']:.1f}ms | Min/Max: {agg['min_ms']:.1f}/{agg['max_ms']:.1f}ms",
    )
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, "Scalability Comparison", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 9)
    col_w = [34, 34, 44, 36, 34]
    headers = ["Users", "RPS", "Avg Latency", "P95 Latency", "Failure %"]
    for i, h in enumerate(headers):
        pdf.cell(col_w[i], 6, h, border=1)
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    for r in comparison_rows:
        vals = [r["users"], r["rps"], r["avg_ms"], r["p95_ms"], r["failure_rate"]]
        for i, v in enumerate(vals):
            pdf.cell(col_w[i], 6, v, border=1)
        pdf.ln()

    pdf.ln(3)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(pdf.epw, 7, "Slowest Endpoints (by P95 Latency)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8)
    for ep in slowest[:8]:
        pdf.set_x(pdf.l_margin)
        pdf.cell(
            pdf.epw,
            5,
            f"{ep['method']} {ep['endpoint']} -> Req={ep['requests']}, Fail={ep['failures']} ({ep['failure_pct']:.2f}%), Avg={ep['avg_ms']:.1f}ms, P95={ep['p95_ms']:.1f}ms, Max={ep['max_ms']:.1f}ms",
            new_x="LMARGIN",
            new_y="NEXT",
        )

    pdf.ln(3)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(pdf.epw, 7, "Analysis & Recommendations", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8)
    for line in findings + bottlenecks + recommendations:
        pdf.set_x(pdf.l_margin)
        clean_ascii = line.encode("latin-1", "replace").decode("latin-1")
        pdf.multi_cell(pdf.epw, 4.5, f"- {clean_ascii}", new_x="LMARGIN", new_y="NEXT")

    pdf.output(str(pdf_path))

    return {
        "csv": str(summary_csv_path),
        "html": str(html_path),
        "markdown": str(md_path),
        "pdf": str(pdf_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate SmartShelf AI performance reports from Locust CSVs.")
    parser.add_argument("--target", required=True, help="Target backend base URL tested")
    parser.add_argument(
        "--run",
        action="append",
        required=True,
        help="Run spec: users=10,spawn_rate=2,duration=15s,csv_prefix=reports/raw_10users",
    )
    parser.add_argument("--prometheus-url", default=None, help="Optional live Prometheus URL (e.g. http://127.0.0.1:9090)")
    parser.add_argument("--out-dir", default="reports", help="Output directory for generated reports")
    args = parser.parse_args()

    parsed_runs = []
    for spec in args.run:
        meta = parse_run_spec(spec)
        stats = load_locust_stats(meta["csv_prefix"])
        parsed_runs.append({**meta, **stats})

    parsed_runs.sort(key=lambda r: r["users"])
    prom_info = query_prometheus_optional(args.prometheus_url)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    outputs = write_outputs(
        out_dir=Path(args.out_dir),
        target_env=args.target,
        generated_at=generated_at,
        runs=parsed_runs,
        prom_info=prom_info,
    )
    print(json.dumps({"generated_at": generated_at, "outputs": outputs}, indent=2))


if __name__ == "__main__":
    main()
