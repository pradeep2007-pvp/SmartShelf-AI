"""Comprehensive tests for async background Workflow Jobs, Product initial stock/unit, and INR formatting."""

from datetime import date, timedelta
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import libsql

from app import create_app
import database
from database import (
    SCHEMA_PATH,
    db_transaction,
    init_db,
    list_database_tables,
    reset_sqlalchemy_engine,
)
from services import auth_service, workflow_service
from utils.config import get_settings


class AsyncWorkflowAndProductsTests(unittest.TestCase):
    """Covers async background workflow orchestration, retries, recovery, Turso upgrade, atomic initial stock, and INR."""

    def setUp(self) -> None:
        self._orig_env = {
            k: os.environ.get(k)
            for k in (
                "ENVIRONMENT",
                "DATABASE_URL",
                "TURSO_DATABASE_URL",
                "TURSO_AUTH_TOKEN",
                "SEMANTIC_INDEX_PATH",
                "SEMANTIC_RETRIEVAL_ENABLED",
                "ALERT_SCHEDULER_ENABLED",
                "REQUIRE_AUTH",
                "GROQ_API_KEY",
            )
        }
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_async_"))
        self.db_path = self.tmp_dir / "async_test.db"

        os.environ["ENVIRONMENT"] = "development"
        os.environ["DATABASE_URL"] = f"sqlite:///{self.db_path.as_posix()}"
        os.environ["SEMANTIC_INDEX_PATH"] = str(self.tmp_dir / "async.faiss")
        os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "false"
        os.environ["ALERT_SCHEDULER_ENABLED"] = "false"
        os.environ["REQUIRE_AUTH"] = "false"
        os.environ.pop("TURSO_DATABASE_URL", None)
        os.environ.pop("TURSO_AUTH_TOKEN", None)
        os.environ.pop("GROQ_API_KEY", None)

        get_settings.cache_clear()
        auth_service.reset_login_rate_limiter()
        reset_sqlalchemy_engine()
        init_db()

    def tearDown(self) -> None:
        # Wait briefly for any daemon workflow thread spawned during the test before removing temp DB
        workers = list(workflow_service._ACTIVE_WORKERS.values())
        for w in workers:
            if w.is_alive():
                w.join(timeout=5.0)
        workflow_service._ACTIVE_WORKERS.clear()
        auth_service.reset_login_rate_limiter()
        reset_sqlalchemy_engine()
        for key, prev in self._orig_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    @staticmethod
    def _poll_until_terminal(client: TestClient, job_id: str, timeout_sec: float = 15.0) -> dict:
        deadline = time.monotonic() + timeout_sec
        latest = None
        while time.monotonic() < deadline:
            res = client.get(f"/api/workflow/status/{job_id}")
            if res.status_code == 200:
                latest = res.json()
                if latest["status"] in ("completed", "partially_completed", "failed"):
                    return latest
            time.sleep(0.05)
        raise AssertionError(f"Job {job_id} did not finish within {timeout_sec}s; last={latest}")

    def _seed_sample_inventory(self, client: TestClient) -> dict:
        exp_soon = (date.today() + timedelta(days=5)).isoformat()
        exp_later = (date.today() + timedelta(days=25)).isoformat()

        r1 = client.post(
            "/api/products",
            json={
                "sku": "SKU-MILK-01",
                "name": "A2 Desi Milk",
                "barcode": "8901000001011",
                "category": "Dairy",
                "unit": "Bottles",
                "purchase_cost": 55.0,
                "selling_price": 80.0,
                "initial_quantity": 25,
                "expiry_date": exp_soon,
                "supplier_name": "Gaushala Dairy",
                "low_stock_threshold": 5,
            },
        )
        self.assertEqual(r1.status_code, 201, r1.text)
        p1 = r1.json()

        r2 = client.post(
            "/api/products",
            json={
                "sku": "SKU-LOAF-02",
                "name": "Multigrain Loaf",
                "barcode": "8901000001028",
                "category": "Bakery",
                "unit": "Packs",
                "purchase_cost": 40.0,
                "selling_price": 65.0,
                "initial_quantity": 18,
                "expiry_date": exp_later,
                "supplier_name": "Artisan Oven",
                "low_stock_threshold": 5,
            },
        )
        self.assertEqual(r2.status_code, 201, r2.text)
        return p1

    def test_async_workflow_queues_immediately_tracks_stages_and_prevents_duplicates(self) -> None:
        stage1_started = threading.Event()
        release_stage1 = threading.Event()
        real_action = workflow_service._run_background_stage_action

        def slow_stage_wrapper(**kwargs):
            if kwargs["stage_key"] == "sqlite_inventory_data":
                stage1_started.set()
                self.assertTrue(release_stage1.wait(timeout=5.0))
            return real_action(**kwargs)

        with TestClient(create_app()) as client:
            self._seed_sample_inventory(client)

            with patch("services.workflow_service._run_background_stage_action", side_effect=slow_stage_wrapper):
                t0 = time.perf_counter()
                run_res = client.post("/api/workflow/run", json={"include_ai": False, "create_draft_campaigns": True})
                elapsed = time.perf_counter() - t0
                self.assertEqual(run_res.status_code, 200, run_res.text)
                self.assertLess(elapsed, 3.0)

                started = run_res.json()
                self.assertTrue(started["success"])
                self.assertEqual(started["status"], "queued")
                self.assertEqual(started["total_stages"], 10)
                job_id = started["job_id"]
                self.assertTrue(job_id.startswith("workflow_"))

                self.assertTrue(stage1_started.wait(timeout=5.0))

                # Duplicate run while job is active must return 409 Conflict
                dup_res = client.post("/api/workflow/run", json={"include_ai": False})
                self.assertEqual(dup_res.status_code, 409)

                # Poll intermediate running state before releasing stage 1
                mid_res = client.get(f"/api/workflow/status/{job_id}")
                self.assertEqual(mid_res.status_code, 200)
                self.assertEqual(mid_res.json()["status"], "running")

                release_stage1.set()
                final = self._poll_until_terminal(client, job_id)

            self.assertEqual(final["status"], "completed")
            self.assertEqual(final["completed_stages"], 10)
            self.assertEqual(final["failed_stages"], 0)
            self.assertEqual(final["progress_percentage"], 100)
            self.assertEqual(len(final["stages"]), 10)

            logs_res = client.get(f"/api/workflow/logs/{job_id}")
            self.assertEqual(logs_res.status_code, 200)
            self.assertEqual(len(logs_res.json()["stages"]), 10)

            latest_res = client.get("/api/workflow/latest")
            self.assertEqual(latest_res.status_code, 200)
            self.assertEqual(latest_res.json()["job"]["job_id"], job_id)

            # Auto-modify disabled must remain true on every run
            compat_status = client.get("/api/workflow/status").json()
            self.assertTrue(compat_status["architecture"]["auto_modify_disabled"])
            self.assertEqual(compat_status["latest_job"]["job_id"], job_id)

    def test_partial_failure_retry_only_runs_unfinished_stages(self) -> None:
        call_counts: dict[str, int] = {}
        should_fail = {"inventory_insights": True}
        real_action = workflow_service._run_background_stage_action

        def controlled_stage(**kwargs):
            skey = kwargs["stage_key"]
            call_counts[skey] = call_counts.get(skey, 0) + 1
            if skey == "inventory_insights" and should_fail["inventory_insights"]:
                raise RuntimeError("Simulated insights stage failure")
            return real_action(**kwargs)

        with TestClient(create_app()) as client:
            self._seed_sample_inventory(client)

            with patch("services.workflow_service._run_background_stage_action", side_effect=controlled_stage):
                start_res = client.post("/api/workflow/run", json={"include_ai": False, "fail_fast": False})
                self.assertEqual(start_res.status_code, 200)
                job_id = start_res.json()["job_id"]
                partial = self._poll_until_terminal(client, job_id)

                self.assertEqual(partial["status"], "partially_completed")
                self.assertEqual(partial["failed_stages"], 1)
                self.assertEqual(partial["completed_stages"], 9)

                # Clear failure and retry ONLY failed/unfinished stage
                should_fail["inventory_insights"] = False
                retry_res = client.post(f"/api/workflow/retry/{job_id}")
                self.assertEqual(retry_res.status_code, 200, retry_res.text)
                self.assertEqual(retry_res.json()["status"], "queued")

                recovered = self._poll_until_terminal(client, job_id)
                self.assertEqual(recovered["status"], "completed")
                self.assertEqual(recovered["failed_stages"], 0)
                self.assertEqual(recovered["completed_stages"], 10)
                self.assertEqual(recovered["progress_percentage"], 100)

                # Completed upstream stages must NOT have been re-executed on retry
                self.assertEqual(call_counts["sqlite_inventory_data"], 1)
                self.assertEqual(call_counts["inventory_monitoring"], 1)
                self.assertEqual(call_counts["inventory_insights"], 2)

    def test_stale_job_recovery_and_owner_approval_gate(self) -> None:
        # Insert an orphaned running job simulating crash/restart
        with db_transaction() as conn:
            conn.execute(
                """
                INSERT INTO Workflow_Jobs (job_id, status, trigger, total_stages, completed_stages, failed_stages, current_stage, progress_percentage)
                VALUES ('workflow_orphaned_01', 'running', 'manual', 10, 2, 0, 'Expiry Prediction', 20);
                """
            )
            conn.execute(
                """
                INSERT INTO Workflow_Job_Stages (job_id, stage_number, stage_key, stage_name, agent_name, status)
                VALUES ('workflow_orphaned_01', 3, 'expiry_prediction', 'Expiry Prediction', 'Expiry Prediction Agent', 'running');
                """
            )

        recovered_count = workflow_service.recover_stale_workflow_jobs()
        self.assertGreaterEqual(recovered_count, 1)

        job = workflow_service.get_workflow_job_status("workflow_orphaned_01")
        self.assertEqual(job["status"], "failed")
        self.assertIn("restart", job["error_message"].lower())
        self.assertEqual(job["stages"][0]["status"], "failed")

        # Verify Shop-Owner Approval Gate enforces RBAC when auth is enabled
        os.environ["REQUIRE_AUTH"] = "true"
        get_settings.cache_clear()
        with db_transaction() as conn:
            u_cur = conn.execute(
                """
                INSERT INTO Users (name, email, password_hash, role, auth_provider)
                VALUES ('Owner', 'owner@smartshelf.local', 'hash', 'owner', 'email');
                """
            )
            owner_id = int(u_cur.lastrowid)
            s_cur = conn.execute(
                """
                INSERT INTO Users (name, email, password_hash, role, auth_provider)
                VALUES ('Staff', 'staff@smartshelf.local', 'hash', 'staff', 'email');
                """
            )
            staff_id = int(s_cur.lastrowid)
            prod_cur = conn.execute(
                """
                INSERT INTO Products (sku, name, barcode, category, description, aisle, purchase_cost, selling_price, low_stock_threshold)
                VALUES ('SKU-APP-01', 'Test Curd', '8901000008881', 'Dairy', '', 'A2', 40.0, 55.0, 5);
                """
            )
            prod_id = int(prod_cur.lastrowid)
            cur = conn.execute(
                """
                INSERT INTO AI_Recommendations (
                    product_id, recommendation_type, recommended_action, rationale, projected_impact, approval_status
                )
                VALUES (?, 'discount', '15% INR bundle discount', 'Accelerate slow batch', 'Save ₹1200', 'pending');
                """,
                (prod_id,),
            )
            rec_id = int(cur.lastrowid)

        with TestClient(create_app()) as client:
            staff_tok = auth_service.create_access_token(
                {"id": staff_id, "email": "staff@smartshelf.local", "name": "Staff", "role": "staff"}
            )
            owner_tok = auth_service.create_access_token(
                {"id": owner_id, "email": "owner@smartshelf.local", "name": "Owner", "role": "owner"}
            )

            deny_res = client.patch(
                f"/api/workflow/approvals/recommendations/{rec_id}",
                headers={"Authorization": f"Bearer {staff_tok}"},
                json={"approval_status": "approved", "notes": "Staff attempt"},
            )
            self.assertEqual(deny_res.status_code, 403)

            allow_res = client.patch(
                f"/api/workflow/approvals/recommendations/{rec_id}",
                headers={"Authorization": f"Bearer {owner_tok}"},
                json={"approval_status": "approved", "notes": "Owner approved"},
            )
            self.assertEqual(allow_res.status_code, 200, allow_res.text)
            self.assertEqual(allow_res.json()["approval_status"], "approved")

    def test_product_initial_stock_atomic_validation_and_inr_backend_outputs(self) -> None:
        with TestClient(create_app()) as client:
            # 1. Reject negative initial_quantity
            bad_qty = client.post(
                "/api/products",
                json={
                    "sku": "SKU-INV-01",
                    "barcode": "8901000009011",
                    "name": "Invalid Qty",
                    "category": "Dairy",
                    "purchase_cost": 50,
                    "selling_price": 75,
                    "initial_quantity": -5,
                },
            )
            self.assertEqual(bad_qty.status_code, 422)

            # 2. Reject positive initial_quantity without expiry_date
            missing_exp = client.post(
                "/api/products",
                json={
                    "sku": "SKU-INV-02",
                    "barcode": "8901000009028",
                    "name": "Missing Expiry",
                    "category": "Dairy",
                    "purchase_cost": 50,
                    "selling_price": 75,
                    "initial_quantity": 10,
                },
            )
            self.assertEqual(missing_exp.status_code, 422)

            # 3. Valid creation creates Product + Supplier + Batch + Stock_Movement('IN') atomically
            exp_date = (date.today() + timedelta(days=12)).isoformat()
            res = client.post(
                "/api/products",
                json={
                    "sku": "SKU-ALM-03",
                    "barcode": "8901000009035",
                    "name": "Organic Almond Milk",
                    "category": "Beverages",
                    "unit": "Bottles",
                    "purchase_cost": 110.0,
                    "selling_price": 145.0,
                    "initial_quantity": 25,
                    "expiry_date": exp_date,
                    "supplier_name": "NutriFarm India",
                },
            )
            self.assertEqual(res.status_code, 201, res.text)
            product = res.json()
            self.assertEqual(product["unit"], "Bottles")
            self.assertEqual(product["total_stock"], 25)
            self.assertEqual(product["batch_count"], 1)

            # Verify DB persistence across Products, Suppliers, Batches, Stock_Movements
            with db_transaction() as conn:
                sup = conn.execute(
                    "SELECT name FROM Suppliers WHERE LOWER(name) = LOWER(?);",
                    ("NutriFarm India",),
                ).fetchone()
                self.assertIsNotNone(sup)

                batch_row = conn.execute(
                    "SELECT quantity, expiry_date FROM Batches WHERE product_id = ?;",
                    (product["id"],),
                ).fetchone()
                self.assertIsNotNone(batch_row)
                self.assertEqual(int(batch_row["quantity"]), 25)
                self.assertEqual(batch_row["expiry_date"], exp_date)

                mov = conn.execute(
                    """
                    SELECT movement_type, quantity_change, reason
                    FROM Stock_Movements
                    WHERE product_id = ?;
                    """,
                    (product["id"],),
                ).fetchone()
                self.assertIsNotNone(mov)
                self.assertEqual(mov["movement_type"], "IN")
                self.assertEqual(int(mov["quantity_change"]), 25)
                self.assertIn("Initial opening stock", mov["reason"])

            # Verify INR currency labels in backend agent modules & prompts (no USD '$<amount>' formatting)
            import re

            backend_root = Path(__file__).resolve().parents[1]
            for rel_path in (
                "agents/expiry_prediction_agent.py",
                "agents/inventory_insights_agent.py",
                "agents/prevention_strategies_agent.py",
                "agents/sales_marketing_agent.py",
                "agents/prompts.py",
                "services/ai_recommendation_service.py",
            ):
                content = (backend_root / rel_path).read_text(encoding="utf-8")
                self.assertIn("₹", content, f"Missing '₹' in {rel_path}")
                if rel_path != "agents/prompts.py":
                    self.assertNotIn("$", content, f"Unexpected '$' found in {rel_path}")
                else:
                    self.assertIsNone(
                        re.search(r"\$(?:\d|\{)", content),
                        f"Unexpected '$<amount>' found in {rel_path}",
                    )

    def test_simulated_turso_schema_upgrade_and_async_workflow(self) -> None:
        sim_turso_path = self.tmp_dir / "sim_turso_upgrade.db"
        raw = libsql.connect(str(sim_turso_path))
        try:
            # Seed baseline schema without new Workflow_Jobs tables or Products.unit column
            schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
            raw.executescript(schema_sql)
            raw.execute("DROP TABLE IF EXISTS Workflow_Job_Stages;")
            raw.execute("DROP TABLE IF EXISTS Workflow_Jobs;")
            raw.execute(
                """
                INSERT INTO Products (sku, name, barcode, category, description, aisle, purchase_cost, selling_price, low_stock_threshold)
                VALUES ('SKU-INR-01', 'Paneer Block', '8901000001998', 'Dairy', '', 'A1', 85.0, 120.0, 10);
                """
            )
            raw.commit()
        finally:
            raw.close()

        os.environ["ENVIRONMENT"] = "production"
        os.environ["TURSO_DATABASE_URL"] = "libsql://smartshelf-prod-pradeepdimmiti.aws-ap-south-1.turso.io"
        os.environ["TURSO_AUTH_TOKEN"] = "turso_async_test_token_123"
        get_settings.cache_clear()
        reset_sqlalchemy_engine()

        real_libsql_connect = libsql.connect

        def fake_turso_connect(*args, **kwargs):
            return real_libsql_connect(str(sim_turso_path))

        with patch.object(database.libsql, "connect", side_effect=fake_turso_connect):
            init_db()
            tables = list_database_tables()
            self.assertEqual(len(tables), 27)
            self.assertIn("Workflow_Jobs", tables)
            self.assertIn("Workflow_Job_Stages", tables)

            with TestClient(create_app()) as client:
                run_res = client.post("/api/workflow/run", json={"include_ai": False})
                self.assertEqual(run_res.status_code, 200, run_res.text)
                final = self._poll_until_terminal(client, run_res.json()["job_id"])
                self.assertEqual(final["status"], "completed")
                self.assertEqual(final["completed_stages"], 10)
