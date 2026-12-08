"""End-to-end verification suite for complete SmartShelf AI multi-agent workflow integration."""

import ast
from datetime import date, timedelta
import os
from pathlib import Path
import tempfile

from fastapi.testclient import TestClient


def assert_zero_direct_agent_coupling() -> int:
    """AST-verifies that no module under agents/ directly imports another sibling agent."""
    agents_dir = Path(__file__).resolve().parent / "agents"
    checked = 0
    for py_file in agents_dir.glob("*.py"):
        checked += 1
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("agents.") and node.module not in (
                    "agents.base_agent",
                    "agents.prompts",
                ):
                    raise AssertionError(
                        f"Direct agent-to-agent import detected in {py_file.name}: from {node.module}"
                    )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("agents.") and alias.name not in (
                        "agents.base_agent",
                        "agents.prompts",
                    ):
                        raise AssertionError(
                            f"Direct agent-to-agent import detected in {py_file.name}: import {alias.name}"
                        )
    return checked


def run_complete_workflow_verification() -> None:
    agent_files_checked = assert_zero_direct_agent_coupling()

    tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_workflow_"))
    db_file = tmp_dir / "test_workflow.db"
    faiss_file = tmp_dir / "test_workflow.faiss"

    os.environ["DATABASE_URL"] = f"sqlite:///{db_file.as_posix()}"
    os.environ["SEMANTIC_INDEX_PATH"] = str(faiss_file)
    os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "true"
    os.environ["ALERT_SCHEDULER_ENABLED"] = "false"

    from utils.config import get_settings

    get_settings.cache_clear()

    from app import app
    from database import init_db
    from services import workflow_service
    from utils.exceptions import AppException

    init_db()

    with TestClient(app) as client:
        today = date.today()
        mfg = (today - timedelta(days=10)).isoformat()

        # 1. Supplier + Products Creation
        sup = client.post(
            "/api/suppliers",
            json={"name": "FreshValley Farms", "lead_time_days": 2},
        )
        assert sup.status_code == 201, sup.text
        supplier_id = sup.json()["id"]

        p_yogurt = client.post(
            "/api/products",
            json={
                "sku": "WF-YOG-01",
                "name": "Greek Yogurt Parfait Cup",
                "barcode": "890888000101",
                "category": "Dairy",
                "description": "High-protein strained Greek yogurt chilled breakfast cup",
                "aisle": "Aisle 2 Cold Chain",
                "supplier_id": supplier_id,
                "purchase_cost": 2.10,
                "selling_price": 4.80,
                "low_stock_threshold": 12,
            },
        ).json()

        p_granola = client.post(
            "/api/products",
            json={
                "sku": "WF-GRA-02",
                "name": "Honey Almond Granola",
                "barcode": "890888000102",
                "category": "Bakery",
                "description": "Crunchy oat clusters toasted with wildflower honey and almonds",
                "aisle": "Aisle 1 Breakfast",
                "supplier_id": supplier_id,
                "purchase_cost": 2.40,
                "selling_price": 5.20,
                "low_stock_threshold": 10,
            },
        ).json()

        p_juice = client.post(
            "/api/products",
            json={
                "sku": "WF-JUI-03",
                "name": "Cold-Pressed Valencia Orange Juice",
                "barcode": "890888000103",
                "category": "Beverages",
                "description": "Fresh chilled citrus beverage with natural vitamin C",
                "aisle": "Aisle 4 Chilled",
                "supplier_id": supplier_id,
                "purchase_cost": 2.80,
                "selling_price": 6.00,
                "low_stock_threshold": 15,
            },
        ).json()

        # 2. Multi-batch Inventory (near-expiry + safe + expired + low stock)
        assert client.post(
            "/api/batches",
            json={
                "batch_number": "LOT-WF-YOG-CRIT",
                "product_id": p_yogurt["id"],
                "supplier_id": supplier_id,
                "manufacturing_date": mfg,
                "expiry_date": (today + timedelta(days=2)).isoformat(),
                "quantity": 28,
                "purchase_cost": 2.10,
            },
        ).status_code == 201

        assert client.post(
            "/api/batches",
            json={
                "batch_number": "LOT-WF-YOG-SAFE",
                "product_id": p_yogurt["id"],
                "supplier_id": supplier_id,
                "manufacturing_date": mfg,
                "expiry_date": (today + timedelta(days=14)).isoformat(),
                "quantity": 18,
                "purchase_cost": 2.10,
            },
        ).status_code == 201

        assert client.post(
            "/api/batches",
            json={
                "batch_number": "LOT-WF-YOG-EXP",
                "product_id": p_yogurt["id"],
                "supplier_id": supplier_id,
                "manufacturing_date": mfg,
                "expiry_date": (today - timedelta(days=2)).isoformat(),
                "quantity": 4,
                "purchase_cost": 2.10,
            },
        ).status_code == 201

        assert client.post(
            "/api/batches",
            json={
                "batch_number": "LOT-WF-GRA-HIGH",
                "product_id": p_granola["id"],
                "supplier_id": supplier_id,
                "manufacturing_date": mfg,
                "expiry_date": (today + timedelta(days=6)).isoformat(),
                "quantity": 22,
                "purchase_cost": 2.40,
            },
        ).status_code == 201

        assert client.post(
            "/api/batches",
            json={
                "batch_number": "LOT-WF-JUI-LOW",
                "product_id": p_juice["id"],
                "supplier_id": supplier_id,
                "manufacturing_date": mfg,
                "expiry_date": (today + timedelta(days=9)).isoformat(),
                "quantity": 6,
                "purchase_cost": 2.80,
            },
        ).status_code == 201

        # 3. Record multi-item co-purchase sales transactions (Yogurt + Granola)
        for idx in range(3):
            sale_res = client.post(
                "/api/sales",
                json={
                    "invoice_number": f"INV-WF-10{idx + 1}",
                    "channel": "In-Store POS",
                    "items": [
                        {"product_id": p_yogurt["id"], "quantity": 2, "unit_price": 4.80},
                        {"product_id": p_granola["id"], "quantity": 1, "unit_price": 5.20},
                    ],
                },
            )
            assert sale_res.status_code == 201, sale_res.text

        # Snapshot pre-workflow prices to prove nothing is auto-modified
        yog_price_before = client.get(f"/api/products/{p_yogurt['id']}").json()["selling_price"]
        yog_stock_before = client.get(f"/api/products/{p_yogurt['id']}").json()["total_stock"]

        # 4. Run full coordinated workflow via POST /api/workflow/run (async job + polling)
        wf_start = client.post(
            "/api/workflow/run",
            json={
                "include_ai": True,
                "create_draft_campaigns": True,
                "trigger": "e2e_test",
                "fail_fast": False,
            },
        )
        assert wf_start.status_code == 200, wf_start.text
        start_body = wf_start.json()
        assert start_body["success"] is True and start_body["job_id"]
        job_id = start_body["job_id"]

        import time as _time
        wf = None
        deadline = _time.monotonic() + 90.0
        while _time.monotonic() < deadline:
            poll_res = client.get(f"/api/workflow/status/{job_id}")
            assert poll_res.status_code == 200, poll_res.text
            wf = poll_res.json()
            if wf["status"] in ("completed", "partially_completed", "failed"):
                break
            _time.sleep(0.25)

        assert wf is not None
        assert wf["status"] == "completed", wf
        assert wf["completed_stages"] == 10, wf
        assert wf["failed_stages"] == 0, wf
        expected_order = [
            "sqlite_inventory_data",
            "inventory_monitoring",
            "expiry_prediction",
            "alert_generation",
            "stock_rotation",
            "inventory_insights",
            "product_relationship_analysis",
            "profit_optimization",
            "prevention_recommendations",
            "shop_owner_approval",
        ]
        assert [s["stage_key"] for s in wf["stages"]] == expected_order

        # Verify expired batch excluded from stock rotation & marketing promotions
        rot_out = wf["module_outputs"]["stock_rotation"]
        assert "LOT-WF-YOG-EXP" in [b["batch_number"] for b in rot_out["quarantine_batches"]]
        assert rot_out["product_rotations"][0]["sell_first_batch"]["batch_number"] != "LOT-WF-YOG-EXP"

        mkt_out = wf["module_outputs"]["sales_marketing"]
        assert mkt_out["drafts_created"] >= 1
        assert all(p["batch_number"] != "LOT-WF-YOG-EXP" for p in mkt_out["profit_optimizations"])

        # Verify persistent SQLite execution logs via GET /api/workflow/status & /runs/{id}
        st_res = client.get("/api/workflow/status")
        assert st_res.status_code == 200, st_res.text
        status_body = st_res.json()
        assert status_body["latest_run"]["id"] == wf["workflow_run_id"]
        assert len(status_body["latest_run"]["stages"]) == 10
        assert status_body["architecture"]["direct_agent_to_agent_imports"] == 0

        run_detail = client.get(f"/api/workflow/runs/{wf['workflow_run_id']}")
        assert run_detail.status_code == 200, run_detail.text
        assert len(run_detail.json()["stages"]) == 10

        # 5. Shop-owner approval workflow (Recommendations + Marketing Campaigns)
        pending_recs = wf["approval_queue"]["pending_recommendations"]
        pending_camps = wf["approval_queue"]["pending_campaigns"]
        assert len(pending_recs) >= 1, wf["approval_queue"]
        assert len(pending_camps) >= 1, wf["approval_queue"]

        rec_approve = client.patch(
            f"/api/workflow/approvals/recommendations/{pending_recs[0]['id']}",
            json={"approval_status": "approved"},
        )
        assert rec_approve.status_code == 200, rec_approve.text
        assert rec_approve.json()["approval_status"] == "approved"

        camp_approve = client.patch(
            f"/api/workflow/approvals/campaigns/{pending_camps[0]['id']}",
            json={"approval_status": "approved"},
        )
        assert camp_approve.status_code == 200, camp_approve.text
        assert camp_approve.json()["approval_status"] == "approved"
        assert camp_approve.json()["campaign_status"] == "active"

        # Confirm prices and batch quantities were NEVER auto-modified
        assert client.get(f"/api/products/{p_yogurt['id']}").json()["selling_price"] == yog_price_before
        assert client.get(f"/api/products/{p_yogurt['id']}").json()["total_stock"] == yog_stock_before

        # 6. Error handling & degraded / fail-fast execution log verification
        def _boom():
            raise RuntimeError("Simulated downstream rotation failure")

        degraded = workflow_service.run_coordinated_workflow(
            include_ai=False,
            create_draft_campaigns=False,
            trigger="error_resilience_test",
            fail_fast=False,
            stage_overrides={"stock_rotation": _boom},
        )
        assert degraded["status"] == "completed_with_warnings", degraded
        assert degraded["stages_failed"] == 1
        assert degraded["stages_completed"] == 9
        failed_stage = next(s for s in degraded["stages"] if s["stage_key"] == "stock_rotation")
        assert failed_stage["status"] == "failed"
        assert "Simulated downstream rotation failure" in failed_stage["error"]

        try:
            workflow_service.run_coordinated_workflow(
                include_ai=False,
                create_draft_campaigns=False,
                trigger="fail_fast_test",
                fail_fast=True,
                stage_overrides={"stock_rotation": _boom},
            )
            raise AssertionError("Expected fail_fast=True to raise AppException")
        except AppException as exc:
            assert exc.code == "WORKFLOW_STAGE_FAILED"

        final_hist = client.get("/api/workflow/status?limit=5").json()["execution_history"]
        assert final_hist[0]["status"] == "failed"
        assert "Simulated downstream rotation failure" in (final_hist[0]["error_message"] or "")

        print(
            "COMPLETE INTEGRATED WORKFLOW TESTS PASSED!",
            {
                "agent_files_checked": agent_files_checked,
                "direct_agent_imports": 0,
                "stages_completed": wf["completed_stages"],
                "draft_campaigns_created": mkt_out["drafts_created"],
                "prevention_recs": wf["summary"]["total_prevention_recommendations"],
                "workflow_runs_logged": len(final_hist),
            },
        )


if __name__ == "__main__":
    run_complete_workflow_verification()
