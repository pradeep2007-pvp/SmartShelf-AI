"""Coordinated SmartShelf AI Workflow Orchestrator integrating all 7 agents via clean service contracts."""

from collections.abc import Callable
from datetime import datetime, timezone
import json
import sqlite3
import time
from typing import Any
import uuid

from database import db_transaction
from schemas import ApprovalUpdate
from services import agent_dispatch_service, sqlite_service
from services.semantic_service import semantic_service
from utils.config import get_settings
from utils.exceptions import AppException, NotFoundException
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()


def _ensure_workflow_log_tables(conn: sqlite3.Connection) -> None:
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


def _fetch_sqlite_baseline() -> dict[str, Any]:
    with db_transaction() as conn:
        counts = {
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


def _fetch_owner_approval_queue() -> dict[str, Any]:
    """Reads authoritative pending/approved/rejected counts for recommendations and marketing campaigns."""
    with db_transaction() as conn:
        rec_rows = conn.execute(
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
        camp_rows = conn.execute(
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
        "execution_history": runs,
        "approval_queue": _fetch_owner_approval_queue(),
        "architecture": {
            "communication_pattern": "service_contracts",
            "direct_agent_to_agent_imports": 0,
            "auto_modify_disabled": True,
        },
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
