"""Coordinated SmartShelf AI Workflow Orchestrator integrating all 7 agents via clean service contracts."""

from collections.abc import Callable
from datetime import datetime, timezone
import json
import sqlite3
import threading
import time
from typing import Any
import uuid

from database import (
    db_transaction,
    get_database_backend,
    get_sqlalchemy_database_url,
)
from schemas import ApprovalUpdate
from services import agent_dispatch_service, sqlite_service
from services.semantic_service import semantic_service
from utils.config import get_settings
from utils.exceptions import AppException, ConflictException, NotFoundException
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()

_JOB_LOCK = threading.Lock()
_ACTIVE_WORKERS: dict[str, threading.Thread] = {}
_ENSURED_WORKFLOW_SCHEMA_KEYS: set[tuple[str, str]] = set()

PIPELINE_STAGE_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {
        "stage_number": 1,
        "stage_key": "sqlite_inventory_data",
        "stage_name": "SQLite / Turso Inventory Data",
        "agent_name": "DatabaseRepository",
    },
    {
        "stage_number": 2,
        "stage_key": "inventory_monitoring",
        "stage_name": "Inventory Monitoring",
        "agent_name": "InventoryMonitoringAgent",
    },
    {
        "stage_number": 3,
        "stage_key": "expiry_prediction",
        "stage_name": "Expiry Prediction",
        "agent_name": "ExpiryPredictionAgent",
    },
    {
        "stage_number": 4,
        "stage_key": "alert_generation",
        "stage_name": "Alert Generation",
        "agent_name": "AlertAgent",
    },
    {
        "stage_number": 5,
        "stage_key": "stock_rotation",
        "stage_name": "FEFO Stock Rotation",
        "agent_name": "StockRotationAgent",
    },
    {
        "stage_number": 6,
        "stage_key": "inventory_insights",
        "stage_name": "Inventory Insights",
        "agent_name": "InventoryInsightsAgent",
    },
    {
        "stage_number": 7,
        "stage_key": "product_relationship_analysis",
        "stage_name": "Product Relationship Analysis",
        "agent_name": "SalesMarketingAgent(Relationships)",
    },
    {
        "stage_number": 8,
        "stage_key": "profit_optimization",
        "stage_name": "Profit Optimization & Marketing",
        "agent_name": "SalesMarketingAgent",
    },
    {
        "stage_number": 9,
        "stage_key": "prevention_recommendations",
        "stage_name": "Prevention Recommendations",
        "agent_name": "PreventionStrategiesAgent",
    },
    {
        "stage_number": 10,
        "stage_key": "shop_owner_approval",
        "stage_name": "Shop-Owner Approval Gate",
        "agent_name": "ApprovalGovernanceService",
    },
)


def _ensure_workflow_log_tables(conn: sqlite3.Connection, *, force: bool = False) -> None:
    schema_key = (get_database_backend(), get_sqlalchemy_database_url())
    if not force and schema_key in _ENSURED_WORKFLOW_SCHEMA_KEYS:
        return

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Workflow_Execution_Logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_uuid TEXT NOT NULL UNIQUE,
            trigger TEXT NOT NULL DEFAULT 'manual',
            status TEXT NOT NULL CHECK (
                status IN ('running', 'completed', 'completed_with_warnings', 'failed')
            ),
            include_ai INTEGER NOT NULL DEFAULT 1 CHECK (include_ai IN (0, 1)),
            create_draft_campaigns INTEGER NOT NULL DEFAULT 1 CHECK (create_draft_campaigns IN (0, 1)),
            total_duration_ms REAL NOT NULL DEFAULT 0,
            stages_completed INTEGER NOT NULL DEFAULT 0,
            stages_failed INTEGER NOT NULL DEFAULT 0,
            summary_json TEXT NOT NULL DEFAULT '{}',
            error_message TEXT,
            started_at TEXT NOT NULL DEFAULT (datetime('now')),
            completed_at TEXT
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Workflow_Stage_Logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workflow_run_id INTEGER NOT NULL,
            step_order INTEGER NOT NULL,
            stage_key TEXT NOT NULL,
            agent_name TEXT NOT NULL,
            status TEXT NOT NULL CHECK (
                status IN ('completed', 'degraded', 'failed', 'skipped')
            ),
            duration_ms REAL NOT NULL DEFAULT 0,
            metrics_json TEXT NOT NULL DEFAULT '{}',
            error_message TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (workflow_run_id) REFERENCES Workflow_Execution_Logs(id) ON DELETE CASCADE
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Workflow_Jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'queued' CHECK (
                status IN ('queued', 'running', 'completed', 'partially_completed', 'failed', 'cancelled')
            ),
            trigger TEXT NOT NULL DEFAULT 'manual',
            include_ai INTEGER NOT NULL DEFAULT 1 CHECK (include_ai IN (0, 1)),
            create_draft_campaigns INTEGER NOT NULL DEFAULT 1 CHECK (create_draft_campaigns IN (0, 1)),
            total_stages INTEGER NOT NULL DEFAULT 10 CHECK (total_stages >= 1),
            completed_stages INTEGER NOT NULL DEFAULT 0 CHECK (completed_stages >= 0),
            failed_stages INTEGER NOT NULL DEFAULT 0 CHECK (failed_stages >= 0),
            current_stage TEXT NOT NULL DEFAULT '',
            progress_percentage INTEGER NOT NULL DEFAULT 0 CHECK (progress_percentage >= 0 AND progress_percentage <= 100),
            params_json TEXT NOT NULL DEFAULT '{}',
            summary_json TEXT NOT NULL DEFAULT '{}',
            module_outputs_json TEXT NOT NULL DEFAULT '{}',
            workflow_run_id INTEGER,
            started_at TEXT,
            completed_at TEXT,
            error_message TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (workflow_run_id) REFERENCES Workflow_Execution_Logs(id) ON DELETE SET NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS Workflow_Job_Stages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL,
            stage_number INTEGER NOT NULL CHECK (stage_number >= 1),
            stage_key TEXT NOT NULL,
            stage_name TEXT NOT NULL,
            agent_name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (
                status IN ('pending', 'running', 'completed', 'failed', 'skipped')
            ),
            started_at TEXT,
            completed_at TEXT,
            execution_time REAL NOT NULL DEFAULT 0.0,
            result_summary TEXT NOT NULL DEFAULT '',
            metrics_json TEXT NOT NULL DEFAULT '{}',
            error_message TEXT NOT NULL DEFAULT '',
            UNIQUE (job_id, stage_number),
            FOREIGN KEY (job_id) REFERENCES Workflow_Jobs(job_id) ON DELETE CASCADE
        );
        """
    )
    _ENSURED_WORKFLOW_SCHEMA_KEYS.add(schema_key)


def _fetch_sqlite_baseline() -> dict[str, Any]:
    backend = get_database_backend()
    with db_transaction() as conn:
        counts = {
            "database_backend": backend,
            "products": int(conn.execute("SELECT COUNT(*) FROM Products;").fetchone()[0]),
            "batches": int(conn.execute("SELECT COUNT(*) FROM Batches;").fetchone()[0]),
            "active_batches": int(
                conn.execute("SELECT COUNT(*) FROM Batches WHERE quantity > 0;").fetchone()[0]
            ),
            "sales": int(conn.execute("SELECT COUNT(*) FROM Sales;").fetchone()[0]),
            "suppliers": int(conn.execute("SELECT COUNT(*) FROM Suppliers;").fetchone()[0]),
            "alerts_active": int(
                conn.execute("SELECT COUNT(*) FROM Alerts WHERE archived = 0;").fetchone()[0]
            ),
        }
    return counts


def _fetch_owner_approval_queue(conn: Any | None = None) -> dict[str, Any]:
    """Reads authoritative pending/approved/rejected counts for recommendations and marketing campaigns."""
    def _query(active_conn: Any):
        rec_rows = active_conn.execute(
            """
            SELECT ar.id, ar.product_id, ar.batch_id, ar.recommendation_type,
                   ar.recommended_action, ar.discount_pct, ar.projected_impact,
                   ar.approval_status, ar.approved_at,
                   p.name AS product_name, p.sku AS sku,
                   psi.strategy_key, psi.risk_level
            FROM AI_Recommendations ar
            JOIN Products p ON p.id = ar.product_id
            LEFT JOIN Prevention_Strategy_Items psi ON psi.recommendation_id = ar.id
            ORDER BY
                CASE ar.approval_status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                ar.id DESC;
            """
        ).fetchall()
        camp_rows = active_conn.execute(
            """
            SELECT mc.*, tp.name AS target_product_name, rp.name AS related_product_name
            FROM Marketing_Campaigns mc
            LEFT JOIN Products tp ON tp.id = mc.target_product_id
            LEFT JOIN Products rp ON rp.id = mc.related_product_id
            ORDER BY
                CASE mc.approval_status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                mc.id DESC;
            """
        ).fetchall()
        return rec_rows, camp_rows

    if conn is not None:
        rec_rows, camp_rows = _query(conn)
    else:
        with db_transaction() as new_conn:
            rec_rows, camp_rows = _query(new_conn)

    recs = [dict(r) for r in rec_rows]
    camps = [dict(r) for r in camp_rows]
    return {
        "approval_required": True,
        "auto_modify_disabled": True,
        "recommendations_summary": {
            "total": len(recs),
            "pending": sum(1 for r in recs if r["approval_status"] == "pending"),
            "approved": sum(1 for r in recs if r["approval_status"] == "approved"),
            "rejected": sum(1 for r in recs if r["approval_status"] == "rejected"),
        },
        "campaigns_summary": {
            "total": len(camps),
            "pending": sum(1 for c in camps if c["approval_status"] == "pending"),
            "approved": sum(1 for c in camps if c["approval_status"] == "approved"),
            "rejected": sum(1 for c in camps if c["approval_status"] == "rejected"),
        },
        "pending_recommendations": [r for r in recs if r["approval_status"] == "pending"][:15],
        "pending_campaigns": [c for c in camps if c["approval_status"] == "pending"][:10],
        "all_campaigns": camps,
    }


def _record_stage_log(
    *,
    workflow_run_id: int,
    step_order: int,
    stage_key: str,
    agent_name: str,
    status: str,
    duration_ms: float,
    metrics: dict[str, Any],
    error_message: str | None = None,
) -> None:
    with db_transaction() as conn:
        _ensure_workflow_log_tables(conn)
        conn.execute(
            """
            INSERT INTO Workflow_Stage_Logs (
                workflow_run_id, step_order, stage_key, agent_name,
                status, duration_ms, metrics_json, error_message
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                workflow_run_id,
                step_order,
                stage_key,
                agent_name,
                status,
                round(duration_ms, 2),
                json.dumps(metrics),
                error_message,
            ),
        )


def _execute_stage(
    *,
    run_uuid: str,
    workflow_run_id: int,
    step_order: int,
    stage_key: str,
    stage_label: str,
    agent_name: str,
    fn: Callable[[], dict[str, Any]],
    metrics_extractor: Callable[[dict[str, Any]], dict[str, Any]],
    stage_trace: list[dict[str, Any]],
    fail_fast: bool = False,
) -> tuple[dict[str, Any] | None, bool]:
    """Executes one pipeline stage with timing, structured execution logging, and error handling."""
    started = time.perf_counter()
    logger.info(
        "[Workflow run_uuid=%s] Stage %d (%s) started via %s",
        run_uuid,
        step_order,
        stage_key,
        agent_name,
    )
    try:
        output = fn()
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        metrics = metrics_extractor(output)
        _record_stage_log(
            workflow_run_id=workflow_run_id,
            step_order=step_order,
            stage_key=stage_key,
            agent_name=agent_name,
            status="completed",
            duration_ms=duration_ms,
            metrics=metrics,
        )
        stage_trace.append(
            {
                "step_order": step_order,
                "stage_key": stage_key,
                "stage_label": stage_label,
                "agent_name": agent_name,
                "status": "completed",
                "duration_ms": duration_ms,
                "metrics": metrics,
                "error": None,
            }
        )
        logger.info(
            "[Workflow run_uuid=%s] Stage %d (%s) completed in %.1fms metrics=%s",
            run_uuid,
            step_order,
            stage_key,
            duration_ms,
            metrics,
        )
        return output, True
    except Exception as exc:
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        err_text = exc.message if isinstance(exc, AppException) else str(exc)
        _record_stage_log(
            workflow_run_id=workflow_run_id,
            step_order=step_order,
            stage_key=stage_key,
            agent_name=agent_name,
            status="failed",
            duration_ms=duration_ms,
            metrics={},
            error_message=err_text,
        )
        stage_trace.append(
            {
                "step_order": step_order,
                "stage_key": stage_key,
                "stage_label": stage_label,
                "agent_name": agent_name,
                "status": "failed",
                "duration_ms": duration_ms,
                "metrics": {},
                "error": err_text,
            }
        )
        logger.error(
            "[Workflow run_uuid=%s] Stage %d (%s) FAILED in %.1fms error=%s",
            run_uuid,
            step_order,
            stage_key,
            duration_ms,
            err_text,
        )
        if fail_fast:
            raise AppException(
                message=f"Workflow stage '{stage_key}' failed: {err_text}",
                status_code=500,
                code="WORKFLOW_STAGE_FAILED",
                details={"run_uuid": run_uuid, "stage_key": stage_key, "error": err_text},
            ) from exc
        return None, False


def run_coordinated_workflow(
    *,
    include_ai: bool = True,
    create_draft_campaigns: bool = True,
    lookback_days: int = 30,
    excess_multiplier: int = 4,
    default_campaign_cost: float = 3.0,
    trigger: str = "manual",
    fail_fast: bool = False,
    stage_overrides: dict[str, Callable[[], dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """
    Executes the full coordinated SmartShelf AI workflow:
    SQLite inventory data -> Inventory Monitoring -> Expiry Prediction -> Alert Generation
    -> Stock Rotation -> Inventory Insights -> Product Relationship Analysis
    -> Profit Optimization -> Prevention Recommendations -> Shop-owner approval.
    """
    run_uuid = str(uuid.uuid4())[:12]
    pipeline_start = time.perf_counter()
    started_at_iso = datetime.now(timezone.utc).isoformat()
    overrides = stage_overrides or {}

    with db_transaction() as conn:
        _ensure_workflow_log_tables(conn)
        cursor = conn.execute(
            """
            INSERT INTO Workflow_Execution_Logs (
                run_uuid, trigger, status, include_ai, create_draft_campaigns, started_at
            )
            VALUES (?, ?, 'running', ?, ?, ?);
            """,
            (
                run_uuid,
                trigger.strip() or "manual",
                1 if include_ai else 0,
                1 if create_draft_campaigns else 0,
                started_at_iso,
            ),
        )
        workflow_run_id = int(cursor.lastrowid)

    logger.info(
        "[Workflow run_uuid=%s id=%d] Pipeline started trigger=%s include_ai=%s create_draft_campaigns=%s",
        run_uuid,
        workflow_run_id,
        trigger,
        include_ai,
        create_draft_campaigns,
    )

    stage_trace: list[dict[str, Any]] = []
    stage_reports: dict[str, dict[str, Any]] = {}
    ok_count = 0
    fail_count = 0

    try:
        # Step 1: SQLite inventory data
        baseline, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=1,
            stage_key="sqlite_inventory_data",
            stage_label="SQLite Inventory Data",
            agent_name="SQLite3Repository",
            fn=overrides.get("sqlite_inventory_data", _fetch_sqlite_baseline),
            metrics_extractor=lambda d: d,
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

        # Step 2: Inventory Monitoring Agent
        inv_report, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=2,
            stage_key="inventory_monitoring",
            stage_label="Inventory Monitoring",
            agent_name="InventoryMonitoringAgent",
            fn=overrides.get(
                "inventory_monitoring",
                lambda: agent_dispatch_service.run_inventory_monitoring(
                    include_ai_explanation=include_ai,
                    excess_multiplier=excess_multiplier,
                ),
            ),
            metrics_extractor=lambda d: {
                "health_score": d["summary"]["health_score"],
                "low_stock_count": d["summary"]["low_stock_count"],
                "excess_stock_count": d["summary"]["excess_stock_count"],
                "multi_batch_count": d["summary"]["multi_batch_count"],
                "explanation_source": d.get("explanation_source", "python_rules"),
            },
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        if inv_report:
            stage_reports["inventory_monitoring"] = inv_report
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

        # Step 3: Expiry Prediction Agent
        pred_report, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=3,
            stage_key="expiry_prediction",
            stage_label="Expiry Prediction",
            agent_name="ExpiryPredictionAgent",
            fn=overrides.get(
                "expiry_prediction",
                lambda: agent_dispatch_service.run_expiry_prediction(
                    include_ai_explanation=include_ai,
                    lookback_days=lookback_days,
                ),
            ),
            metrics_extractor=lambda d: {
                "batches_evaluated": len(d.get("predictions", [])),
                "estimated_unsold_units": d["summary"]["estimated_total_unsold_units"],
                "estimated_wastage_cost": d["summary"]["estimated_total_wastage_cost"],
                "explanation_source": d.get("explanation_source", "python_rules"),
            },
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        if pred_report:
            stage_reports["expiry_prediction"] = pred_report
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

        # Step 4: Alert Generation Agent
        alert_report, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=4,
            stage_key="alert_generation",
            stage_label="Alert Generation",
            agent_name="AlertAgent",
            fn=overrides.get(
                "alert_generation",
                lambda: agent_dispatch_service.run_alert_generation(
                    trigger=f"workflow:{trigger}"
                ),
            ),
            metrics_extractor=lambda d: d["alert_counts"],
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        if alert_report:
            stage_reports["alert_generation"] = alert_report
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

        # Step 5: Stock Rotation Agent (FEFO)
        rot_report, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=5,
            stage_key="stock_rotation",
            stage_label="FEFO Stock Rotation",
            agent_name="StockRotationAgent",
            fn=overrides.get(
                "stock_rotation",
                lambda: agent_dispatch_service.run_stock_rotation(include_ai_explanation=False),
            ),
            metrics_extractor=lambda d: {
                "sellable_queue_count": d["summary"]["sellable_batches_count"],
                "immediate_attention_count": d["summary"]["immediate_attention_count"],
                "expired_excluded_count": d["summary"]["expired_excluded_count"],
            },
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        if rot_report:
            stage_reports["stock_rotation"] = rot_report
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

        # Step 6: Inventory Insights Agent
        ins_report, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=6,
            stage_key="inventory_insights",
            stage_label="Inventory Insights",
            agent_name="InventoryInsightsAgent",
            fn=overrides.get(
                "inventory_insights",
                lambda: agent_dispatch_service.run_inventory_insights(
                    include_ai_explanation=False,
                    lookback_days=lookback_days,
                ),
            ),
            metrics_extractor=lambda d: {
                "category_count": len(d.get("categories", [])),
                "fast_movers": len(d.get("fast_moving_products", [])),
                "slow_movers": len(d.get("slow_moving_products", [])),
                "shortages": len(d.get("stock_shortages", [])),
            },
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        if ins_report:
            stage_reports["inventory_insights"] = ins_report
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

        # Step 7: Product Relationship Analysis (reuses Expiry Prediction report!)
        rel_report, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=7,
            stage_key="product_relationship_analysis",
            stage_label="Product Relationship Analysis",
            agent_name="SalesMarketingAgent(Relationships)",
            fn=overrides.get(
                "product_relationship_analysis",
                lambda: agent_dispatch_service.run_product_relationship_analysis(
                    expiry_report=pred_report
                ),
            ),
            metrics_extractor=lambda d: {
                "total_relationships": d.get("total_relationships", 0),
                "co_purchase_pairs": d.get("co_purchase_pairs", 0),
            },
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

        # Step 8: Profit Optimization & Draft Marketing Campaigns (reuses upstream stage outputs)
        mkt_report, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=8,
            stage_key="profit_optimization",
            stage_label="Profit Optimization & Marketing",
            agent_name="SalesMarketingAgent",
            fn=overrides.get(
                "profit_optimization",
                lambda: agent_dispatch_service.run_sales_marketing(
                    include_ai_explanation=include_ai,
                    create_draft_campaigns=create_draft_campaigns,
                    default_campaign_cost=default_campaign_cost,
                    expiry_report=pred_report,
                    inventory_report=inv_report,
                    precomputed_relationships=(
                        rel_report.get("relationships") if rel_report else None
                    ),
                ),
            ),
            metrics_extractor=lambda d: {
                "batches_optimized": len(d.get("profit_optimizations", [])),
                "drafts_created": d.get("drafts_created", 0),
                "relationships_analyzed": len(d.get("product_relationships", [])),
                "explanation_source": d.get("explanation_source", "python_rules"),
            },
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        if mkt_report:
            stage_reports["sales_marketing"] = mkt_report
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

        # Step 9: Prevention Recommendations (8 strategies integrated without duplicating upstream runs)
        prev_report, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=9,
            stage_key="prevention_recommendations",
            stage_label="Prevention Recommendations",
            agent_name="PreventionStrategiesAgent",
            fn=overrides.get(
                "prevention_recommendations",
                lambda: agent_dispatch_service.run_prevention_strategies(
                    include_ai_explanation=include_ai,
                    stage_reports=stage_reports,
                ),
            ),
            metrics_extractor=lambda d: {
                "total_recommendations": d["summary"]["total_recommendations"],
                "pending_count": d["summary"]["pending_count"],
                "explanation_source": d.get("explanation_source", "python_rules"),
            },
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

        # Step 10: Shop-Owner Approval Queue & Non-Blocking Semantic Sync
        def _finalize_owner_approval_step() -> dict[str, Any]:
            if get_settings().semantic_retrieval_enabled:
                try:
                    semantic_service.sync_index(force_rebuild=False)
                except Exception as exc:
                    logger.debug("Workflow semantic sync skipped cleanly: %s", exc)
            return _fetch_owner_approval_queue()

        approval_queue, ok = _execute_stage(
            run_uuid=run_uuid,
            workflow_run_id=workflow_run_id,
            step_order=10,
            stage_key="shop_owner_approval",
            stage_label="Shop-Owner Approval Gate",
            agent_name="ApprovalGovernanceService",
            fn=overrides.get("shop_owner_approval", _finalize_owner_approval_step),
            metrics_extractor=lambda d: {
                "pending_recommendations": d["recommendations_summary"]["pending"],
                "pending_campaigns": d["campaigns_summary"]["pending"],
                "auto_modify_disabled": True,
            },
            stage_trace=stage_trace,
            fail_fast=fail_fast,
        )
        ok_count += 1 if ok else 0
        fail_count += 0 if ok else 1

    except AppException as exc:
        total_ms = round((time.perf_counter() - pipeline_start) * 1000, 2)
        with db_transaction() as conn:
            _ensure_workflow_log_tables(conn)
            conn.execute(
                """
                UPDATE Workflow_Execution_Logs
                SET status = 'failed',
                    total_duration_ms = ?,
                    stages_completed = ?,
                    stages_failed = ?,
                    error_message = ?,
                    completed_at = datetime('now')
                WHERE id = ?;
                """,
                (total_ms, ok_count, fail_count + 1, exc.message, workflow_run_id),
            )
        raise

    total_ms = round((time.perf_counter() - pipeline_start) * 1000, 2)
    final_status = "completed" if fail_count == 0 else "completed_with_warnings"
    summary_payload = {
        "baseline": baseline or {},
        "health_score": (inv_report or {}).get("summary", {}).get("health_score"),
        "estimated_wastage_cost": (pred_report or {}).get("summary", {}).get("estimated_total_wastage_cost"),
        "active_alerts": (alert_report or {}).get("alert_counts", {}).get("active"),
        "relationships_count": (rel_report or {}).get("total_relationships"),
        "drafts_created": (mkt_report or {}).get("drafts_created", 0),
        "total_prevention_recommendations": (prev_report or {}).get("summary", {}).get("total_recommendations"),
        "pending_recommendations": (approval_queue or {}).get("recommendations_summary", {}).get("pending", 0),
        "pending_campaigns": (approval_queue or {}).get("campaigns_summary", {}).get("pending", 0),
    }

    with db_transaction() as conn:
        _ensure_workflow_log_tables(conn)
        conn.execute(
            """
            UPDATE Workflow_Execution_Logs
            SET status = ?,
                total_duration_ms = ?,
                stages_completed = ?,
                stages_failed = ?,
                summary_json = ?,
                completed_at = datetime('now')
            WHERE id = ?;
            """,
            (
                final_status,
                total_ms,
                ok_count,
                fail_count,
                json.dumps(summary_payload),
                workflow_run_id,
            ),
        )

    logger.info(
        "[Workflow run_uuid=%s id=%d] Finished status=%s duration_ms=%.1f completed=%d failed=%d",
        run_uuid,
        workflow_run_id,
        final_status,
        total_ms,
        ok_count,
        fail_count,
    )

    return {
        "workflow_run_id": workflow_run_id,
        "run_uuid": run_uuid,
        "trigger": trigger,
        "status": final_status,
        "started_at": started_at_iso,
        "total_duration_ms": total_ms,
        "stages_completed": ok_count,
        "stages_failed": fail_count,
        "summary": summary_payload,
        "stages": stage_trace,
        "approval_queue": approval_queue or _fetch_owner_approval_queue(),
        "module_outputs": {
            "inventory_monitoring": inv_report,
            "expiry_prediction": pred_report,
            "alert_generation": alert_report,
            "stock_rotation": rot_report,
            "inventory_insights": ins_report,
            "sales_marketing": mkt_report,
            "prevention_strategies": prev_report,
        },
        "architecture": {
            "communication_pattern": "service_contracts",
            "direct_agent_to_agent_imports": 0,
            "auto_modify_disabled": True,
        },
    }


def _hydrate_run_row(conn: sqlite3.Connection, run_row: sqlite3.Row) -> dict[str, Any]:
    run_dict = dict(run_row)
    run_dict["include_ai"] = bool(run_dict["include_ai"])
    run_dict["create_draft_campaigns"] = bool(run_dict["create_draft_campaigns"])
    try:
        run_dict["summary"] = json.loads(run_dict.pop("summary_json", "{}") or "{}")
    except json.JSONDecodeError:
        run_dict["summary"] = {}

    stage_rows = conn.execute(
        """
        SELECT * FROM Workflow_Stage_Logs
        WHERE workflow_run_id = ?
        ORDER BY step_order ASC, id ASC;
        """,
        (run_dict["id"],),
    ).fetchall()
    stages = []
    for sr in stage_rows:
        sd = dict(sr)
        try:
            sd["metrics"] = json.loads(sd.pop("metrics_json", "{}") or "{}")
        except json.JSONDecodeError:
            sd["metrics"] = {}
        stages.append(sd)
    run_dict["stages"] = stages
    return run_dict


def get_workflow_status(*, limit: int = 10) -> dict[str, Any]:
    """Returns workflow execution log history, latest run stages, and live approval queue."""
    with db_transaction() as conn:
        _ensure_workflow_log_tables(conn)
        rows = conn.execute(
            """
            SELECT * FROM Workflow_Execution_Logs
            ORDER BY id DESC
            LIMIT ?;
            """,
            (limit,),
        ).fetchall()
        runs = [_hydrate_run_row(conn, r) for r in rows]

    return {
        "latest_run": runs[0] if runs else None,
        "latest_job": get_latest_workflow_job(include_approval_queue=False).get("job"),
        "execution_history": runs,
        "approval_queue": _fetch_owner_approval_queue(),
        "architecture": {
            "communication_pattern": "service_contracts",
            "direct_agent_to_agent_imports": 0,
            "auto_modify_disabled": True,
        },
    }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _serialize_workflow_job(
    conn: Any,
    job_row: Any,
    *,
    include_module_outputs: bool = True,
    include_approval_queue: bool = True,
) -> dict[str, Any]:
    jid = str(job_row["job_id"])
    stage_rows = conn.execute(
        """
        SELECT * FROM Workflow_Job_Stages
        WHERE job_id = ?
        ORDER BY stage_number ASC, id ASC;
        """,
        (jid,),
    ).fetchall()

    stages: list[dict[str, Any]] = []
    for sr in stage_rows:
        sd = dict(sr)
        try:
            metrics = json.loads(sd.pop("metrics_json", "{}") or "{}")
        except json.JSONDecodeError:
            metrics = {}
        sd["step_order"] = sd["stage_number"]
        sd["stage_label"] = sd["stage_name"]
        sd["duration_ms"] = round(float(sd.get("execution_time") or 0.0) * 1000.0, 2)
        sd["metrics"] = metrics
        sd["error"] = sd.get("error_message") or None
        stages.append(sd)

    try:
        summary = json.loads(job_row["summary_json"] or "{}")
    except json.JSONDecodeError:
        summary = {}

    module_outputs: dict[str, Any] = {}
    if include_module_outputs:
        try:
            module_outputs = json.loads(job_row["module_outputs_json"] or "{}")
        except json.JSONDecodeError:
            module_outputs = {}

    payload: dict[str, Any] = {
        "id": int(job_row["id"]),
        "job_id": jid,
        "workflow_run_id": job_row["workflow_run_id"],
        "status": job_row["status"],
        "trigger": job_row["trigger"],
        "include_ai": bool(job_row["include_ai"]),
        "create_draft_campaigns": bool(job_row["create_draft_campaigns"]),
        "total_stages": int(job_row["total_stages"]),
        "completed_stages": int(job_row["completed_stages"]),
        "failed_stages": int(job_row["failed_stages"]),
        "current_stage": job_row["current_stage"] or "",
        "progress_percentage": int(job_row["progress_percentage"] or 0),
        "started_at": job_row["started_at"],
        "completed_at": job_row["completed_at"],
        "error_message": job_row["error_message"] or "",
        "created_at": job_row["created_at"],
        "updated_at": job_row["updated_at"],
        "summary": summary,
        "stages": stages,
    }
    if include_module_outputs:
        payload["module_outputs"] = module_outputs
    if include_approval_queue:
        payload["approval_queue"] = _fetch_owner_approval_queue(conn=conn)
    return payload


def recover_stale_workflow_jobs() -> int:
    """Marks orphaned queued/running background jobs as failed after an unexpected server restart."""
    recovered = 0
    now_iso = _utc_now_iso()
    with _JOB_LOCK:
        with db_transaction() as conn:
            _ensure_workflow_log_tables(conn, force=True)
            stale_rows = conn.execute(
                "SELECT id, job_id, workflow_run_id FROM Workflow_Jobs WHERE status IN ('queued', 'running');"
            ).fetchall()
            for row in stale_rows:
                jid = str(row["job_id"])
                worker = _ACTIVE_WORKERS.get(jid)
                if worker is not None and worker.is_alive():
                    continue
                msg = "Workflow interrupted due to server restart before completion. You can retry unfinished stages."
                conn.execute(
                    """
                    UPDATE Workflow_Jobs
                    SET status = 'failed',
                        error_message = ?,
                        completed_at = COALESCE(completed_at, ?),
                        updated_at = datetime('now')
                    WHERE job_id = ?;
                    """,
                    (msg, now_iso, jid),
                )
                conn.execute(
                    """
                    UPDATE Workflow_Job_Stages
                    SET status = 'failed',
                        error_message = 'Interrupted by server restart.',
                        completed_at = COALESCE(completed_at, ?)
                    WHERE job_id = ? AND status = 'running';
                    """,
                    (now_iso, jid),
                )
                if row["workflow_run_id"] is not None:
                    conn.execute(
                        """
                        UPDATE Workflow_Execution_Logs
                        SET status = 'failed',
                            error_message = ?,
                            completed_at = COALESCE(completed_at, datetime('now'))
                        WHERE id = ? AND status = 'running';
                        """,
                        (msg, int(row["workflow_run_id"])),
                    )
                recovered += 1
    if recovered:
        logger.warning("Recovered %d interrupted workflow background job(s) after restart.", recovered)
    return recovered


def _run_background_stage_action(
    *,
    stage_key: str,
    params: dict[str, Any],
    outputs: dict[str, Any],
    overrides: dict[str, Callable[[], dict[str, Any]]],
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Executes one stage reusing existing agent functions and upstream cached stage outputs."""
    include_ai = bool(params.get("include_ai", True))
    create_drafts = bool(params.get("create_draft_campaigns", True))
    lookback_days = int(params.get("lookback_days", 30))
    excess_multiplier = int(params.get("excess_multiplier", 4))
    default_campaign_cost = float(params.get("default_campaign_cost", 3.0))
    trigger = str(params.get("trigger", "manual"))

    if stage_key == "sqlite_inventory_data":
        out = overrides.get(stage_key, _fetch_sqlite_baseline)()
        outputs["baseline"] = out
        summary = f"{out.get('products', 0)} products, {out.get('active_batches', 0)} active batches ({out.get('database_backend', 'db')})"
        return out, out, summary

    if stage_key == "inventory_monitoring":
        out = overrides.get(
            stage_key,
            lambda: agent_dispatch_service.run_inventory_monitoring(
                include_ai_explanation=include_ai,
                excess_multiplier=excess_multiplier,
            ),
        )()
        outputs["inventory_monitoring"] = out
        metrics = {
            "health_score": out["summary"]["health_score"],
            "low_stock_count": out["summary"]["low_stock_count"],
            "excess_stock_count": out["summary"]["excess_stock_count"],
            "multi_batch_count": out["summary"]["multi_batch_count"],
            "explanation_source": out.get("explanation_source", "python_rules"),
        }
        summary = f"Health {metrics['health_score']}% · {metrics['low_stock_count']} low-stock, {metrics['excess_stock_count']} excess"
        return out, metrics, summary

    if stage_key == "expiry_prediction":
        out = overrides.get(
            stage_key,
            lambda: agent_dispatch_service.run_expiry_prediction(
                include_ai_explanation=include_ai,
                lookback_days=lookback_days,
            ),
        )()
        outputs["expiry_prediction"] = out
        metrics = {
            "batches_evaluated": len(out.get("predictions", [])),
            "estimated_unsold_units": out["summary"]["estimated_total_unsold_units"],
            "estimated_wastage_cost": out["summary"]["estimated_total_wastage_cost"],
            "explanation_source": out.get("explanation_source", "python_rules"),
        }
        summary = f"{metrics['batches_evaluated']} batches · ₹{metrics['estimated_wastage_cost']} wastage exposure"
        return out, metrics, summary

    if stage_key == "alert_generation":
        out = overrides.get(
            stage_key,
            lambda: agent_dispatch_service.run_alert_generation(trigger=f"workflow:{trigger}"),
        )()
        outputs["alert_generation"] = out
        metrics = out["alert_counts"]
        summary = f"{metrics.get('active', 0)} active alert(s) generated"
        return out, metrics, summary

    if stage_key == "stock_rotation":
        out = overrides.get(
            stage_key,
            lambda: agent_dispatch_service.run_stock_rotation(include_ai_explanation=False),
        )()
        outputs["stock_rotation"] = out
        metrics = {
            "sellable_queue_count": out["summary"]["sellable_batches_count"],
            "immediate_attention_count": out["summary"]["immediate_attention_count"],
            "expired_excluded_count": out["summary"]["expired_excluded_count"],
        }
        summary = f"{metrics['sellable_queue_count']} FEFO batch(es); {metrics['expired_excluded_count']} expired excluded"
        return out, metrics, summary

    if stage_key == "inventory_insights":
        out = overrides.get(
            stage_key,
            lambda: agent_dispatch_service.run_inventory_insights(
                include_ai_explanation=False,
                lookback_days=lookback_days,
            ),
        )()
        outputs["inventory_insights"] = out
        metrics = {
            "category_count": len(out.get("categories", [])),
            "fast_movers": len(out.get("fast_moving_products", [])),
            "slow_movers": len(out.get("slow_moving_products", [])),
            "shortages": len(out.get("stock_shortages", [])),
        }
        summary = f"{metrics['category_count']} categories, {metrics['fast_movers']} fast movers, {metrics['slow_movers']} slow movers"
        return out, metrics, summary

    if stage_key == "product_relationship_analysis":
        pred_report = outputs.get("expiry_prediction")
        out = overrides.get(
            stage_key,
            lambda: agent_dispatch_service.run_product_relationship_analysis(
                expiry_report=pred_report
            ),
        )()
        outputs["product_relationship_analysis"] = out
        metrics = {
            "total_relationships": out.get("total_relationships", 0),
            "co_purchase_pairs": out.get("co_purchase_pairs", 0),
        }
        summary = f"{metrics['total_relationships']} relationship(s), {metrics['co_purchase_pairs']} co-purchase pair(s)"
        return out, metrics, summary

    if stage_key == "profit_optimization":
        pred_report = outputs.get("expiry_prediction")
        inv_report = outputs.get("inventory_monitoring")
        rel_report = outputs.get("product_relationship_analysis")
        out = overrides.get(
            stage_key,
            lambda: agent_dispatch_service.run_sales_marketing(
                include_ai_explanation=include_ai,
                create_draft_campaigns=create_drafts,
                default_campaign_cost=default_campaign_cost,
                expiry_report=pred_report,
                inventory_report=inv_report,
                precomputed_relationships=(
                    rel_report.get("relationships") if rel_report else None
                ),
            ),
        )()
        outputs["sales_marketing"] = out
        metrics = {
            "batches_optimized": len(out.get("profit_optimizations", [])),
            "drafts_created": out.get("drafts_created", 0),
            "relationships_analyzed": len(out.get("product_relationships", [])),
            "explanation_source": out.get("explanation_source", "python_rules"),
        }
        summary = f"{metrics['batches_optimized']} optimized, {metrics['drafts_created']} draft campaign(s)"
        return out, metrics, summary

    if stage_key == "prevention_recommendations":
        out = overrides.get(
            stage_key,
            lambda: agent_dispatch_service.run_prevention_strategies(
                include_ai_explanation=include_ai,
                stage_reports=outputs,
            ),
        )()
        outputs["prevention_strategies"] = out
        metrics = {
            "total_recommendations": out["summary"]["total_recommendations"],
            "pending_count": out["summary"]["pending_count"],
            "explanation_source": out.get("explanation_source", "python_rules"),
        }
        summary = f"{metrics['total_recommendations']} strategy recommendation(s) ({metrics['pending_count']} pending approval)"
        return out, metrics, summary

    # Stage 10: Shop-Owner Approval Gate (advisory-only; never auto-modifies prices/stock)
    def _approval_gate() -> dict[str, Any]:
        if get_settings().semantic_retrieval_enabled:
            try:
                semantic_service.sync_index(force_rebuild=False)
            except Exception as exc:
                logger.debug("Workflow semantic sync skipped cleanly: %s", exc)
        return _fetch_owner_approval_queue()

    out = overrides.get(stage_key, _approval_gate)()
    metrics = {
        "pending_recommendations": out["recommendations_summary"]["pending"],
        "pending_campaigns": out["campaigns_summary"]["pending"],
        "auto_modify_disabled": True,
    }
    summary = f"{metrics['pending_recommendations']} pending recommendations, {metrics['pending_campaigns']} pending campaigns"
    return out, metrics, summary


def _execute_workflow_job_worker(
    job_id: str,
    *,
    retry_failed_only: bool = False,
    stage_overrides: dict[str, Callable[[], dict[str, Any]]] | None = None,
) -> None:
    """Background worker executing stages sequentially with real-time persisted DB progress."""
    overrides = stage_overrides or {}
    pipeline_start = time.perf_counter()

    try:
        with db_transaction() as conn:
            job_row = conn.execute(
                "SELECT * FROM Workflow_Jobs WHERE job_id = ?;",
                (job_id,),
            ).fetchone()
            if not job_row:
                return
            params = json.loads(job_row["params_json"] or "{}")
            outputs = json.loads(job_row["module_outputs_json"] or "{}")
            workflow_run_id = job_row["workflow_run_id"]
            fail_fast = bool(params.get("fail_fast", False))

            stage_rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM Workflow_Job_Stages WHERE job_id = ? ORDER BY stage_number ASC;",
                    (job_id,),
                ).fetchall()
            ]

            conn.execute(
                """
                UPDATE Workflow_Jobs
                SET status = 'running',
                    started_at = COALESCE(started_at, ?),
                    completed_at = NULL,
                    error_message = '',
                    updated_at = datetime('now')
                WHERE job_id = ?;
                """,
                (_utc_now_iso(), job_id),
            )

        aborted_fail_fast = False
        for idx, srow in enumerate(stage_rows):
            snum = int(srow["stage_number"])
            skey = srow["stage_key"]
            sname = srow["stage_name"]
            agent_name = srow["agent_name"]

            if retry_failed_only and srow["status"] == "completed":
                continue

            if aborted_fail_fast:
                with db_transaction() as conn:
                    conn.execute(
                        """
                        UPDATE Workflow_Job_Stages
                        SET status = 'skipped',
                            error_message = 'Skipped due to earlier fail_fast failure.'
                        WHERE job_id = ? AND stage_number = ?;
                        """,
                        (job_id, snum),
                    )
                continue

            stage_start_perf = time.perf_counter()
            stage_start_iso = _utc_now_iso()
            with db_transaction() as conn:
                conn.execute(
                    """
                    UPDATE Workflow_Jobs
                    SET current_stage = ?,
                        updated_at = datetime('now')
                    WHERE job_id = ?;
                    """,
                    (sname, job_id),
                )
                conn.execute(
                    """
                    UPDATE Workflow_Job_Stages
                    SET status = 'running',
                        started_at = ?,
                        completed_at = NULL,
                        error_message = ''
                    WHERE job_id = ? AND stage_number = ?;
                    """,
                    (stage_start_iso, job_id, snum),
                )

            try:
                _out, metrics, result_summary = _run_background_stage_action(
                    stage_key=skey,
                    params=params,
                    outputs=outputs,
                    overrides=overrides,
                )
                elapsed_sec = round(time.perf_counter() - stage_start_perf, 3)
                elapsed_ms = round(elapsed_sec * 1000.0, 2)
                done_iso = _utc_now_iso()

                with db_transaction() as conn:
                    conn.execute(
                        """
                        UPDATE Workflow_Job_Stages
                        SET status = 'completed',
                            completed_at = ?,
                            execution_time = ?,
                            result_summary = ?,
                            metrics_json = ?,
                            error_message = ''
                        WHERE job_id = ? AND stage_number = ?;
                        """,
                        (done_iso, elapsed_sec, result_summary, json.dumps(metrics), job_id, snum),
                    )
                    if workflow_run_id is not None:
                        conn.execute(
                            """
                            INSERT INTO Workflow_Stage_Logs (
                                workflow_run_id, step_order, stage_key, agent_name,
                                status, duration_ms, metrics_json, error_message
                            ) VALUES (?, ?, ?, ?, 'completed', ?, ?, NULL);
                            """,
                            (int(workflow_run_id), snum, skey, agent_name, elapsed_ms, json.dumps(metrics)),
                        )

                    counts_row = conn.execute(
                        """
                        SELECT
                            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS comp_cnt,
                            SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS fail_cnt,
                            COUNT(*) AS tot_cnt
                        FROM Workflow_Job_Stages
                        WHERE job_id = ?;
                        """,
                        (job_id,),
                    ).fetchone()
                    comp_cnt = int(counts_row["comp_cnt"] or 0)
                    fail_cnt = int(counts_row["fail_cnt"] or 0)
                    tot_cnt = max(1, int(counts_row["tot_cnt"] or 10))
                    pct = min(100, int(round(((comp_cnt + fail_cnt) / tot_cnt) * 100)))

                    conn.execute(
                        """
                        UPDATE Workflow_Jobs
                        SET completed_stages = ?,
                            failed_stages = ?,
                            progress_percentage = ?,
                            module_outputs_json = ?,
                            updated_at = datetime('now')
                        WHERE job_id = ?;
                        """,
                        (comp_cnt, fail_cnt, pct, json.dumps(outputs), job_id),
                    )
            except Exception as exc:
                elapsed_sec = round(time.perf_counter() - stage_start_perf, 3)
                elapsed_ms = round(elapsed_sec * 1000.0, 2)
                err_text = exc.message if isinstance(exc, AppException) else str(exc)
                done_iso = _utc_now_iso()

                with db_transaction() as conn:
                    conn.execute(
                        """
                        UPDATE Workflow_Job_Stages
                        SET status = 'failed',
                            completed_at = ?,
                            execution_time = ?,
                            error_message = ?
                        WHERE job_id = ? AND stage_number = ?;
                        """,
                        (done_iso, elapsed_sec, err_text, job_id, snum),
                    )
                    if workflow_run_id is not None:
                        conn.execute(
                            """
                            INSERT INTO Workflow_Stage_Logs (
                                workflow_run_id, step_order, stage_key, agent_name,
                                status, duration_ms, metrics_json, error_message
                            ) VALUES (?, ?, ?, ?, 'failed', ?, '{}', ?);
                            """,
                            (int(workflow_run_id), snum, skey, agent_name, elapsed_ms, err_text),
                        )

                    counts_row = conn.execute(
                        """
                        SELECT
                            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS comp_cnt,
                            SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS fail_cnt,
                            COUNT(*) AS tot_cnt
                        FROM Workflow_Job_Stages
                        WHERE job_id = ?;
                        """,
                        (job_id,),
                    ).fetchone()
                    comp_cnt = int(counts_row["comp_cnt"] or 0)
                    fail_cnt = int(counts_row["fail_cnt"] or 0)
                    tot_cnt = max(1, int(counts_row["tot_cnt"] or 10))
                    pct = min(100, int(round(((comp_cnt + fail_cnt) / tot_cnt) * 100)))

                    conn.execute(
                        """
                        UPDATE Workflow_Jobs
                        SET completed_stages = ?,
                            failed_stages = ?,
                            progress_percentage = ?,
                            error_message = ?,
                            updated_at = datetime('now')
                        WHERE job_id = ?;
                        """,
                        (comp_cnt, fail_cnt, pct, err_text, job_id),
                    )
                if fail_fast:
                    aborted_fail_fast = True

        total_ms = round((time.perf_counter() - pipeline_start) * 1000.0, 2)
        summary_payload = {
            "baseline": outputs.get("baseline", {}),
            "health_score": (outputs.get("inventory_monitoring") or {}).get("summary", {}).get("health_score"),
            "estimated_wastage_cost": (outputs.get("expiry_prediction") or {}).get("summary", {}).get("estimated_total_wastage_cost"),
            "active_alerts": (outputs.get("alert_generation") or {}).get("alert_counts", {}).get("active"),
            "relationships_count": (outputs.get("product_relationship_analysis") or {}).get("total_relationships"),
            "drafts_created": (outputs.get("sales_marketing") or {}).get("drafts_created", 0),
            "total_prevention_recommendations": (outputs.get("prevention_strategies") or {}).get("summary", {}).get("total_recommendations"),
        }

        with db_transaction() as conn:
            counts_row = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS comp_cnt,
                    SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS fail_cnt,
                    COUNT(*) AS tot_cnt
                FROM Workflow_Job_Stages
                WHERE job_id = ?;
                """,
                (job_id,),
            ).fetchone()
            comp_cnt = int(counts_row["comp_cnt"] or 0)
            fail_cnt = int(counts_row["fail_cnt"] or 0)

            if fail_cnt == 0 and comp_cnt == len(PIPELINE_STAGE_DEFINITIONS):
                final_job_status = "completed"
                legacy_status = "completed"
            elif comp_cnt > 0 and fail_cnt > 0 and not aborted_fail_fast:
                final_job_status = "partially_completed"
                legacy_status = "completed_with_warnings"
            else:
                final_job_status = "failed"
                legacy_status = "failed"

            conn.execute(
                """
                UPDATE Workflow_Jobs
                SET status = ?,
                    completed_stages = ?,
                    failed_stages = ?,
                    current_stage = 'Finished',
                    progress_percentage = ?,
                    summary_json = ?,
                    module_outputs_json = ?,
                    completed_at = ?,
                    updated_at = datetime('now')
                WHERE job_id = ?;
                """,
                (
                    final_job_status,
                    comp_cnt,
                    fail_cnt,
                    100 if final_job_status in ("completed", "partially_completed") else int(round(((comp_cnt + fail_cnt) / len(PIPELINE_STAGE_DEFINITIONS)) * 100)),
                    json.dumps(summary_payload),
                    json.dumps(outputs),
                    _utc_now_iso(),
                    job_id,
                ),
            )

            if workflow_run_id is not None:
                conn.execute(
                    """
                    UPDATE Workflow_Execution_Logs
                    SET status = ?,
                        total_duration_ms = ?,
                        stages_completed = ?,
                        stages_failed = ?,
                        summary_json = ?,
                        completed_at = datetime('now')
                    WHERE id = ?;
                    """,
                    (
                        legacy_status,
                        total_ms,
                        comp_cnt,
                        fail_cnt,
                        json.dumps(summary_payload),
                        int(workflow_run_id),
                    ),
                )
    except Exception as exc:
        logger.exception("Workflow background worker crashed for job_id=%s: %s", job_id, exc)
        try:
            with db_transaction() as conn:
                conn.execute(
                    """
                    UPDATE Workflow_Jobs
                    SET status = 'failed',
                        error_message = ?,
                        completed_at = ?,
                        updated_at = datetime('now')
                    WHERE job_id = ?;
                    """,
                    (str(exc), _utc_now_iso(), job_id),
                )
        except Exception:
            pass
    finally:
        with _JOB_LOCK:
            _ACTIVE_WORKERS.pop(job_id, None)


def start_workflow_job(
    *,
    include_ai: bool = True,
    create_draft_campaigns: bool = True,
    lookback_days: int = 30,
    excess_multiplier: int = 4,
    default_campaign_cost: float = 3.0,
    trigger: str = "manual",
    fail_fast: bool = False,
    stage_overrides: dict[str, Callable[[], dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Creates a queued background workflow job and immediately returns its job_id."""
    queue_start = time.perf_counter()
    now_iso = _utc_now_iso()

    with _JOB_LOCK:
        with db_transaction() as conn:
            try:
                _ensure_workflow_log_tables(conn)
                active_rows = conn.execute(
                    "SELECT job_id, status FROM Workflow_Jobs WHERE status IN ('queued', 'running') ORDER BY id DESC;"
                ).fetchall()
            except Exception as exc:
                if "no such table" not in str(exc).lower():
                    raise
                _ensure_workflow_log_tables(conn, force=True)
                active_rows = conn.execute(
                    "SELECT job_id, status FROM Workflow_Jobs WHERE status IN ('queued', 'running') ORDER BY id DESC;"
                ).fetchall()
            for arow in active_rows:
                ajid = str(arow["job_id"])
                worker = _ACTIVE_WORKERS.get(ajid)
                if worker is not None and worker.is_alive():
                    raise ConflictException(
                        message=f"Workflow job '{ajid}' is already {arow['status']}.",
                        details={"job_id": ajid, "status": arow["status"]},
                    )
                # Recover dead thread entries cleanly instead of blocking forever
                conn.execute(
                    """
                    UPDATE Workflow_Jobs
                    SET status = 'failed',
                        error_message = 'Previous worker thread exited unexpectedly.',
                        completed_at = COALESCE(completed_at, ?),
                        updated_at = datetime('now')
                    WHERE job_id = ?;
                    """,
                    (now_iso, ajid),
                )

            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            short_id = uuid.uuid4().hex[:6]
            job_id = f"workflow_{stamp}_{short_id}"
            run_uuid = str(uuid.uuid4())[:12]

            params = {
                "include_ai": include_ai,
                "create_draft_campaigns": create_draft_campaigns,
                "lookback_days": lookback_days,
                "excess_multiplier": excess_multiplier,
                "default_campaign_cost": default_campaign_cost,
                "trigger": trigger.strip() or "manual",
                "fail_fast": fail_fast,
            }

            exec_cur = conn.execute(
                """
                INSERT INTO Workflow_Execution_Logs (
                    run_uuid, trigger, status, include_ai, create_draft_campaigns, started_at
                ) VALUES (?, ?, 'running', ?, ?, ?);
                """,
                (
                    run_uuid,
                    params["trigger"],
                    1 if include_ai else 0,
                    1 if create_draft_campaigns else 0,
                    now_iso,
                ),
            )
            workflow_run_id = int(exec_cur.lastrowid)

            conn.execute(
                """
                INSERT INTO Workflow_Jobs (
                    job_id, status, trigger, include_ai, create_draft_campaigns,
                    total_stages, completed_stages, failed_stages, current_stage,
                    progress_percentage, params_json, workflow_run_id
                ) VALUES (?, 'queued', ?, ?, ?, ?, 0, 0, ?, 0, ?, ?);
                """,
                (
                    job_id,
                    params["trigger"],
                    1 if include_ai else 0,
                    1 if create_draft_campaigns else 0,
                    len(PIPELINE_STAGE_DEFINITIONS),
                    PIPELINE_STAGE_DEFINITIONS[0]["stage_name"],
                    json.dumps(params),
                    workflow_run_id,
                ),
            )

            # Insert all 10 initial stage rows in ONE SQL statement to minimize remote DB round-trips
            stage_placeholders = ", ".join(
                "(?, ?, ?, ?, ?, 'pending')" for _ in PIPELINE_STAGE_DEFINITIONS
            )
            stage_params: list[Any] = []
            for st in PIPELINE_STAGE_DEFINITIONS:
                stage_params.extend(
                    (
                        job_id,
                        st["stage_number"],
                        st["stage_key"],
                        st["stage_name"],
                        st["agent_name"],
                    )
                )
            conn.execute(
                f"""
                INSERT INTO Workflow_Job_Stages (
                    job_id, stage_number, stage_key, stage_name, agent_name, status
                ) VALUES {stage_placeholders};
                """,
                tuple(stage_params),
            )

        worker = threading.Thread(
            target=_execute_workflow_job_worker,
            kwargs={
                "job_id": job_id,
                "retry_failed_only": False,
                "stage_overrides": stage_overrides,
            },
            daemon=True,
            name=f"wf-{job_id}",
        )
        _ACTIVE_WORKERS[job_id] = worker
        worker.start()

    queue_duration_ms = round((time.perf_counter() - queue_start) * 1000.0, 2)
    logger.info(
        "[Workflow job_id=%s workflow_run_id=%d] Queued asynchronously in %.1fms",
        job_id,
        workflow_run_id,
        queue_duration_ms,
    )

    initial_stages = [
        {
            "stage_number": st["stage_number"],
            "step_order": st["stage_number"],
            "stage_key": st["stage_key"],
            "stage_name": st["stage_name"],
            "stage_label": st["stage_name"],
            "agent_name": st["agent_name"],
            "status": "pending",
            "duration_ms": 0.0,
            "execution_time": 0.0,
            "result_summary": "",
            "metrics": {},
            "error": None,
        }
        for st in PIPELINE_STAGE_DEFINITIONS
    ]

    return {
        "success": True,
        "job_id": job_id,
        "workflow_run_id": workflow_run_id,
        "status": "queued",
        "trigger": params["trigger"],
        "include_ai": include_ai,
        "create_draft_campaigns": create_draft_campaigns,
        "current_stage": PIPELINE_STAGE_DEFINITIONS[0]["stage_name"],
        "progress_percentage": 0,
        "total_stages": len(PIPELINE_STAGE_DEFINITIONS),
        "completed_stages": 0,
        "failed_stages": 0,
        "queue_duration_ms": queue_duration_ms,
        "stages": initial_stages,
        "message": "AI pipeline execution started.",
    }


def get_workflow_job_status(job_id: str) -> dict[str, Any]:
    """Returns real-time status, progress percentage, and ordered stages for one workflow job."""
    with db_transaction() as conn:
        _ensure_workflow_log_tables(conn)
        row = conn.execute(
            "SELECT * FROM Workflow_Jobs WHERE job_id = ?;",
            (job_id,),
        ).fetchone()
        if not row:
            raise NotFoundException(f"Workflow job '{job_id}' not found.")
        return _serialize_workflow_job(conn, row)


def get_workflow_job_logs(job_id: str) -> dict[str, Any]:
    """Returns persisted stage-by-stage execution logs and timings for one workflow job."""
    job = get_workflow_job_status(job_id)
    return {
        "job_id": job["job_id"],
        "status": job["status"],
        "total_stages": job["total_stages"],
        "completed_stages": job["completed_stages"],
        "failed_stages": job["failed_stages"],
        "progress_percentage": job["progress_percentage"],
        "stages": job["stages"],
    }


def get_latest_workflow_job(*, include_approval_queue: bool = True) -> dict[str, Any]:
    """Returns the latest asynchronous workflow job (if any) and live approval queue."""
    with db_transaction() as conn:
        _ensure_workflow_log_tables(conn)
        row = conn.execute(
            "SELECT * FROM Workflow_Jobs ORDER BY id DESC LIMIT 1;"
        ).fetchone()
        serialized = (
            _serialize_workflow_job(
                conn,
                row,
                include_module_outputs=True,
                include_approval_queue=include_approval_queue,
            )
            if row
            else None
        )
    if not include_approval_queue:
        return {"job": serialized}
    return {
        "job": serialized,
        "approval_queue": (
            serialized["approval_queue"]
            if serialized and "approval_queue" in serialized
            else _fetch_owner_approval_queue()
        ),
    }


def retry_failed_workflow_stages(
    job_id: str,
    *,
    stage_overrides: dict[str, Callable[[], dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Re-queues ONLY failed/pending stages for an interrupted or partially completed job."""
    with _JOB_LOCK:
        with db_transaction() as conn:
            _ensure_workflow_log_tables(conn)
            row = conn.execute(
                "SELECT * FROM Workflow_Jobs WHERE job_id = ?;",
                (job_id,),
            ).fetchone()
            if not row:
                raise NotFoundException(f"Workflow job '{job_id}' not found.")
            if row["status"] in ("queued", "running"):
                worker = _ACTIVE_WORKERS.get(job_id)
                if worker is not None and worker.is_alive():
                    raise ConflictException(f"Workflow job '{job_id}' is currently {row['status']}.")

            unfinished = conn.execute(
                """
                SELECT COUNT(*) FROM Workflow_Job_Stages
                WHERE job_id = ? AND status IN ('failed', 'pending', 'skipped');
                """,
                (job_id,),
            ).fetchone()[0]
            if int(unfinished or 0) == 0:
                return _serialize_workflow_job(conn, row)

            conn.execute(
                """
                UPDATE Workflow_Job_Stages
                SET status = 'pending',
                    error_message = ''
                WHERE job_id = ? AND status IN ('failed', 'skipped', 'running');
                """,
                (job_id,),
            )
            conn.execute(
                """
                UPDATE Workflow_Jobs
                SET status = 'queued',
                    failed_stages = 0,
                    error_message = '',
                    completed_at = NULL,
                    updated_at = datetime('now')
                WHERE job_id = ?;
                """,
                (job_id,),
            )

        worker = threading.Thread(
            target=_execute_workflow_job_worker,
            kwargs={
                "job_id": job_id,
                "retry_failed_only": True,
                "stage_overrides": stage_overrides,
            },
            daemon=True,
            name=f"wf-retry-{job_id}",
        )
        _ACTIVE_WORKERS[job_id] = worker
        worker.start()

    return {
        "success": True,
        "job_id": job_id,
        "status": "queued",
        "message": "Retrying failed/unfinished stages while preserving completed stages.",
    }


def get_workflow_run(run_id: int) -> dict[str, Any]:
    """Fetches a specific workflow run and its ordered stage logs."""
    with db_transaction() as conn:
        _ensure_workflow_log_tables(conn)
        row = conn.execute(
            "SELECT * FROM Workflow_Execution_Logs WHERE id = ?;",
            (run_id,),
        ).fetchone()
        if not row:
            raise NotFoundException(f"Workflow run {run_id} not found.")
        return _hydrate_run_row(conn, row)


def approve_workflow_recommendation(
    recommendation_id: int,
    payload: ApprovalUpdate,
) -> dict[str, Any]:
    result = sqlite_service.update_ai_recommendation_approval(recommendation_id, payload)
    logger.info(
        "[Workflow Approval] recommendation_id=%d updated to status=%s",
        recommendation_id,
        payload.approval_status,
    )
    return result


def approve_workflow_campaign(
    campaign_id: int,
    payload: ApprovalUpdate,
) -> dict[str, Any]:
    result = sqlite_service.update_campaign_approval(campaign_id, payload)
    logger.info(
        "[Workflow Approval] campaign_id=%d updated to status=%s campaign_status=%s",
        campaign_id,
        payload.approval_status,
        result.get("campaign_status"),
    )
    return result
