"""Comprehensive automated Python test suite covering all SmartShelf AI backend business logic, APIs, security, and error handling."""

from datetime import date, timedelta
import json
import os
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest

from fastapi.testclient import TestClient
from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    RateLimitError,
)
import httpx

from app import create_app
from database import create_sqlite_connection, init_db
from pydantic import BaseModel
from services.groq_service import GroqService
from utils.config import get_settings
from utils.expiry_utils import calculate_remaining_days, classify_expiry_risk
from utils.logging_utils import redact_secrets


class _MockSampleSchema(BaseModel):
    message: str


class SmartShelfCompleteBackendTests(unittest.TestCase):
    """Comprehensive suite covering CRUD, persistence, FEFO, alerts, prediction, relationships, profit, auth, and Groq failures."""

    def setUp(self) -> None:
        self._orig_env = {
            k: os.environ.get(k)
            for k in (
                "DATABASE_URL",
                "SEMANTIC_INDEX_PATH",
                "SEMANTIC_RETRIEVAL_ENABLED",
                "ALERT_SCHEDULER_ENABLED",
                "REQUIRE_AUTH",
                "GROQ_API_KEY",
            )
        }
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_suite_"))
        self.db_path = self.tmp_dir / "suite.db"
        self.faiss_path = self.tmp_dir / "suite.faiss"

        os.environ["DATABASE_URL"] = f"sqlite:///{self.db_path.as_posix()}"
        os.environ["SEMANTIC_INDEX_PATH"] = str(self.faiss_path)
        os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "false"
        os.environ["ALERT_SCHEDULER_ENABLED"] = "false"
        os.environ["REQUIRE_AUTH"] = "false"
        get_settings.cache_clear()

        init_db()
        self.app = create_app()
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        for key, prev in self._orig_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # ------------------------------------------------------------------
    # Helper seeders
    # ------------------------------------------------------------------
    def _create_product(
        self,
        *,
        sku: str,
        name: str,
        barcode: str,
        category: str = "Dairy",
        cost: float = 2.0,
        price: float = 5.0,
        threshold: int = 10,
        description: str = "",
    ) -> dict:
        res = self.client.post(
            "/api/products",
            json={
                "sku": sku,
                "name": name,
                "barcode": barcode,
                "category": category,
                "description": description,
                "aisle": "Aisle 1",
                "purchase_cost": cost,
                "selling_price": price,
                "low_stock_threshold": threshold,
            },
        )
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()

    def _create_batch(
        self,
        *,
        batch_number: str,
        product_id: int,
        days_until_expiry: int,
        quantity: int,
        cost: float = 2.0,
    ) -> dict:
        today = date.today()
        mfg = (today - timedelta(days=15)).isoformat()
        exp = (today + timedelta(days=days_until_expiry)).isoformat()
        res = self.client.post(
            "/api/batches",
            json={
                "batch_number": batch_number,
                "product_id": product_id,
                "manufacturing_date": mfg,
                "expiry_date": exp,
                "quantity": quantity,
                "purchase_cost": cost,
            },
        )
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()

    # ------------------------------------------------------------------
    # 2 & 3. Product CRUD + Batch CRUD
    # ------------------------------------------------------------------
    def test_product_and_batch_crud_lifecycle(self) -> None:
        prod = self._create_product(
            sku="PRD-CRUD-1",
            name="Fresh Almond Milk",
            barcode="890100001001",
            category="Beverages",
            cost=2.5,
            price=5.5,
            description="Unsweetened almond beverage",
        )
        pid = prod["id"]

        # Read / list / filter
        listed = self.client.get("/api/products", params={"search": "Almond", "category": "Beverages"})
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()), 1)

        # Conflict on duplicate SKU
        dup = self.client.post(
            "/api/products",
            json={
                "sku": "PRD-CRUD-1",
                "name": "Duplicate SKU",
                "barcode": "890100001999",
                "category": "Beverages",
                "purchase_cost": 1.5,
                "selling_price": 3.5,
            },
        )
        self.assertEqual(dup.status_code, 409)

        # Update product
        upd = self.client.put(
            f"/api/products/{pid}",
            json={
                "sku": "PRD-CRUD-1",
                "name": "Organic Almond Milk 1L",
                "barcode": "890100001001",
                "category": "Beverages",
                "description": "Updated unsweetened milk",
                "aisle": "Aisle 2",
                "purchase_cost": 2.6,
                "selling_price": 5.9,
                "low_stock_threshold": 12,
            },
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["name"], "Organic Almond Milk 1L")
        self.assertEqual(upd.json()["selling_price"], 5.9)

        # Batch CRUD
        b1 = self._create_batch(batch_number="LOT-CRUD-A", product_id=pid, days_until_expiry=10, quantity=25)
        b2 = self._create_batch(batch_number="LOT-CRUD-B", product_id=pid, days_until_expiry=-2, quantity=5)

        prod_batches = self.client.get(f"/api/products/{pid}/batches").json()
        self.assertEqual(prod_batches["batch_count"], 2)
        self.assertEqual(prod_batches["sellable_stock"], 25)
        self.assertEqual(prod_batches["expired_stock"], 5)

        today = date.today()
        b1_upd = self.client.put(
            f"/api/batches/{b1['id']}",
            json={
                "batch_number": "LOT-CRUD-A",
                "product_id": pid,
                "manufacturing_date": (today - timedelta(days=10)).isoformat(),
                "expiry_date": (today + timedelta(days=4)).isoformat(),
                "quantity": 30,
                "purchase_cost": 2.6,
            },
        )
        self.assertEqual(b1_upd.status_code, 200)
        self.assertEqual(b1_upd.json()["quantity"], 30)
        self.assertEqual(b1_upd.json()["expiry_risk"], "high")

        self.assertEqual(self.client.delete(f"/api/batches/{b2['id']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/batches/{b2['id']}").status_code, 404)

        self.assertEqual(self.client.delete(f"/api/products/{pid}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/products/{pid}").status_code, 404)

    # ------------------------------------------------------------------
    # 4. SQLite3 persistence & Restart Durability
    # ------------------------------------------------------------------
    def test_sqlite_persistence_survives_app_restart(self) -> None:
        prod = self._create_product(
            sku="PERSIST-01",
            name="Persisted Sourdough",
            barcode="890100002001",
            category="Bakery",
            cost=2.0,
            price=6.0,
            threshold=10,
        )
        batch = self._create_batch(
            batch_number="LOT-PERSIST-1",
            product_id=prod["id"],
            days_until_expiry=2,
            quantity=12,
            cost=2.0,
        )
        sale = self.client.post(
            "/api/sales",
            json={
                "invoice_number": "INV-PERSIST-1",
                "channel": "In-Store POS",
                "items": [{"product_id": prod["id"], "quantity": 4, "unit_price": 6.0}],
            },
        )
        self.assertEqual(sale.status_code, 201, sale.text)

        wf = self.client.post(
            "/api/workflow/run",
            json={"include_ai": False, "create_draft_campaigns": True, "trigger": "restart_test"},
        )
        self.assertEqual(wf.status_code, 200, wf.text)
        wf_body = wf.json()
        run_id = wf_body["workflow_run_id"]
        job_id = wf_body["job_id"]
        self.assertEqual(wf_body["status"], "queued")

        import time as _time
        for _ in range(80):
            poll = self.client.get(f"/api/workflow/status/{job_id}").json()
            if poll["status"] in ("completed", "partially_completed", "failed"):
                break
            _time.sleep(0.05)
        self.assertEqual(poll["status"], "completed")

        # Simulate server shutdown & cold restart on the exact same SQLite database
        self.client.__exit__(None, None, None)
        get_settings.cache_clear()
        restarted_app = create_app()
        self.client = TestClient(restarted_app)
        self.client.__enter__()

        prod_after = self.client.get(f"/api/products/{prod['id']}")
        self.assertEqual(prod_after.status_code, 200)
        self.assertEqual(prod_after.json()["name"], "Persisted Sourdough")
        self.assertEqual(prod_after.json()["total_stock"], 8)  # 12 - 4 persisted

        batch_after = self.client.get(f"/api/batches/{batch['id']}")
        self.assertEqual(batch_after.status_code, 200)
        self.assertEqual(batch_after.json()["quantity"], 8)

        sales_after = self.client.get("/api/sales").json()
        self.assertEqual(len(sales_after), 1)
        self.assertEqual(sales_after[0]["invoice_number"], "INV-PERSIST-1")

        wf_after = self.client.get(f"/api/workflow/runs/{run_id}")
        self.assertEqual(wf_after.status_code, 200)
        self.assertEqual(wf_after.json()["status"], "completed")

    # ------------------------------------------------------------------
    # 5 & 7. Sales recording, FEFO deduction, No Expired Sold, No Negative Stock
    # ------------------------------------------------------------------
    def test_sales_fefo_blocks_expired_and_negative_stock(self) -> None:
        prod = self._create_product(
            sku="SLS-FEFO-1",
            name="Greek Yogurt",
            barcode="890100003001",
            cost=1.8,
            price=4.5,
        )
        b_exp = self._create_batch(batch_number="LOT-SLS-EXP", product_id=prod["id"], days_until_expiry=-1, quantity=10)
        b_early = self._create_batch(batch_number="LOT-SLS-EARLY", product_id=prod["id"], days_until_expiry=2, quantity=5)
        b_later = self._create_batch(batch_number="LOT-SLS-LATER", product_id=prod["id"], days_until_expiry=12, quantity=10)

        # Direct attempt to sell an expired batch must fail cleanly
        sell_exp = self.client.post(
            "/api/sales",
            json={
                "invoice_number": "INV-BAD-EXP",
                "items": [{"product_id": prod["id"], "batch_id": b_exp["id"], "quantity": 1, "unit_price": 4.5}],
            },
        )
        self.assertEqual(sell_exp.status_code, 400)
        self.assertIn("expired", sell_exp.text.lower())

        # Attempt to oversell (total sellable is 15, not counting expired 10) -> must fail and prevent negative stock!
        oversell = self.client.post(
            "/api/sales",
            json={
                "invoice_number": "INV-OVER-1",
                "items": [{"product_id": prod["id"], "quantity": 16, "unit_price": 4.5}],
            },
        )
        self.assertEqual(oversell.status_code, 400)

        # Verify all batch quantities untouched after failed oversell
        self.assertEqual(self.client.get(f"/api/batches/{b_exp['id']}").json()["quantity"], 10)
        self.assertEqual(self.client.get(f"/api/batches/{b_early['id']}").json()["quantity"], 5)
        self.assertEqual(self.client.get(f"/api/batches/{b_later['id']}").json()["quantity"], 10)

        # Valid auto-FEFO sale of 7 units -> drains 5 from b_early + 2 from b_later, zero from b_exp!
        valid_sale = self.client.post(
            "/api/sales",
            json={
                "invoice_number": "INV-OK-FEFO",
                "items": [{"product_id": prod["id"], "quantity": 7, "unit_price": 4.5}],
            },
        )
        self.assertEqual(valid_sale.status_code, 201, valid_sale.text)
        self.assertEqual(self.client.get(f"/api/batches/{b_exp['id']}").json()["quantity"], 10)
        self.assertEqual(self.client.get(f"/api/batches/{b_early['id']}").json()["quantity"], 0)
        self.assertEqual(self.client.get(f"/api/batches/{b_later['id']}").json()["quantity"], 8)

    # ------------------------------------------------------------------
    # 6 & 7. Expiry Calculations & Stock Rotation FEFO Agent
    # ------------------------------------------------------------------
    def test_expiry_boundaries_and_stock_rotation_agent(self) -> None:
        today = date.today()
        cases = [
            (-5, "expired", False),
            (-1, "expired", False),
            (0, "critical", True),
            (2, "critical", True),
            (3, "high", True),
            (7, "high", True),
            (8, "medium", True),
            (15, "medium", True),
            (16, "safe", True),
        ]
        for delta, expected_tier, expected_sell in cases:
            exp_iso = (today + timedelta(days=delta)).isoformat()
            rem = calculate_remaining_days(exp_iso, reference_date=today)
            tier, sell_allowed = classify_expiry_risk(rem)
            self.assertEqual(tier, expected_tier, f"Failed for delta={delta}")
            self.assertEqual(sell_allowed, expected_sell, f"Failed sell_allowed for delta={delta}")

        prod = self._create_product(sku="ROT-1", name="Artisan Cheese", barcode="890100004001")
        b_exp = self._create_batch(batch_number="LOT-ROT-EXP", product_id=prod["id"], days_until_expiry=-3, quantity=4)
        self._create_batch(batch_number="LOT-ROT-SAFE", product_id=prod["id"], days_until_expiry=20, quantity=12)
        self._create_batch(batch_number="LOT-ROT-FIRST", product_id=prod["id"], days_until_expiry=1, quantity=6)
        self._create_batch(batch_number="LOT-ROT-MID", product_id=prod["id"], days_until_expiry=5, quantity=9)

        rot = self.client.get("/api/agents/stock-rotation", params={"include_ai": False}).json()
        queue_numbers = [b["batch_number"] for b in rot["fefo_queue"]]
        self.assertEqual(queue_numbers, ["LOT-ROT-FIRST", "LOT-ROT-MID", "LOT-ROT-SAFE"])
        self.assertNotIn("LOT-ROT-EXP", queue_numbers)
        self.assertEqual(rot["product_rotations"][0]["sell_first_batch"]["batch_number"], "LOT-ROT-FIRST")

        # Attempting to log an expired batch into sell rotation must be rejected
        bad_rot_log = self.client.post(
            "/api/agents/stock-rotation/history",
            json={
                "product_id": prod["id"],
                "batch_id": b_exp["id"],
                "action_taken": "Front-face for sale",
            },
        )
        self.assertEqual(bad_rot_log.status_code, 400)

    # ------------------------------------------------------------------
    # 8. Alert Generation & Duplicate Prevention
    # ------------------------------------------------------------------
    def test_alert_generation_no_duplicates_and_read_status(self) -> None:
        prod = self._create_product(
            sku="ALT-1",
            name="Fresh Paneer",
            barcode="890100005001",
            threshold=15,
        )
        self._create_batch(batch_number="LOT-ALT-CRIT", product_id=prod["id"], days_until_expiry=1, quantity=5)
        self._create_batch(batch_number="LOT-ALT-EXP", product_id=prod["id"], days_until_expiry=-2, quantity=3)

        r1 = self.client.post("/api/agents/alerts-monitor/run")
        self.assertEqual(r1.status_code, 200)
        body1 = r1.json()
        # Critical expiry + expired + low stock (sellable 5 <= 15) = 3 alerts
        self.assertEqual(body1["alert_counts"]["active"], 3)

        # Second identical run must generate 0 new alerts (no duplicates!)
        r2 = self.client.post("/api/agents/alerts-monitor/run")
        body2 = r2.json()
        self.assertEqual(body2["sync_stats"]["expiry_alerts_created"], 0)
        self.assertEqual(body2["sync_stats"]["low_stock_alerts_created"], 0)
        self.assertEqual(body2["alert_counts"]["active"], 3)

        # Read/unread toggle persistence
        alert_id = body2["alerts"][0]["id"]
        tog = self.client.patch(f"/api/alerts/{alert_id}/toggle-read")
        self.assertEqual(tog.status_code, 200)
        self.assertTrue(tog.json()["is_read"])

    # ------------------------------------------------------------------
    # 9. Expiry Prediction & Clear Estimate Labelling
    # ------------------------------------------------------------------
    def test_expiry_prediction_math_and_estimate_labelling(self) -> None:
        prod = self._create_product(
            sku="PRED-1",
            name="Cold-Pressed Orange Juice",
            barcode="890100006001",
            cost=2.0,
            price=5.0,
        )
        self._create_batch(batch_number="LOT-PRED-OK", product_id=prod["id"], days_until_expiry=5, quantity=50, cost=2.0)
        self._create_batch(batch_number="LOT-PRED-EXP", product_id=prod["id"], days_until_expiry=-1, quantity=10, cost=2.0)

        pred_res = self.client.get("/api/agents/expiry-prediction", params={"include_ai": False})
        self.assertEqual(pred_res.status_code, 200)
        body = pred_res.json()

        self.assertIn("estimate", body.get("estimate_disclaimer", "").lower())
        valid_pred = next(p for p in body["predictions"] if p["batch_number"] == "LOT-PRED-OK")
        self.assertTrue(valid_pred["is_estimate"])
        self.assertIn(valid_pred["confidence_level"], {"low", "medium", "high"})
        # With zero sales history, expected sales ~ 0, estimated unsold ~ 50, wastage cost = 50 * 2.0 = 100.0
        self.assertEqual(valid_pred["estimated_unsold_quantity"], 50.0)
        self.assertEqual(valid_pred["estimated_wastage_cost"], 100.0)

        exp_pred = next(p for p in body["predictions"] if p["batch_number"] == "LOT-PRED-EXP")
        self.assertFalse(exp_pred["sell_allowed"])
        self.assertEqual(exp_pred["prevention_recommendation"]["strategy_type"], "quarantine")

    # ------------------------------------------------------------------
    # 10, 11 & 12. Relationship Analysis, Exact Profit Math & Combo Recommendations
    # ------------------------------------------------------------------
    def test_relationships_profit_calculations_and_combo_campaigns(self) -> None:
        yogurt = self._create_product(
            sku="MKT-YOG",
            name="Greek Yogurt",
            barcode="890100007001",
            category="Dairy",
            cost=2.0,
            price=5.0,
        )
        granola = self._create_product(
            sku="MKT-GRA",
            name="Honey Granola",
            barcode="890100007002",
            category="Bakery",
            cost=2.5,
            price=6.0,
        )
        self._create_batch(batch_number="LOT-MKT-CRIT", product_id=yogurt["id"], days_until_expiry=2, quantity=20, cost=2.0)
        self._create_batch(batch_number="LOT-MKT-SAFE", product_id=granola["id"], days_until_expiry=25, quantity=30, cost=2.5)

        # Record 3 real co-purchases so relationship engine links Yogurt + Granola factually
        for i in range(3):
            s = self.client.post(
                "/api/sales",
                json={
                    "invoice_number": f"INV-MKT-{i}",
                    "items": [
                        {"product_id": yogurt["id"], "quantity": 1, "unit_price": 5.0},
                        {"product_id": granola["id"], "quantity": 1, "unit_price": 6.0},
                    ],
                },
            )
            self.assertEqual(s.status_code, 201)

        mkt_res = self.client.post(
            "/api/agents/sales-marketing/analyze",
            json={"include_ai": False, "create_draft_campaigns": True, "default_campaign_cost": 3.0},
        )
        self.assertEqual(mkt_res.status_code, 200, mkt_res.text)
        mkt = mkt_res.json()

        # Co-purchase pattern verified
        rels = mkt["product_relationships"]
        self.assertTrue(len(rels) >= 1)
        top_rel = rels[0]
        self.assertEqual(top_rel["co_purchase_count"], 3)
        self.assertIn("Purchased together in 3", top_rel["reason"])

        # Exact profit math verified on Yogurt batch
        opt = next(o for o in mkt["profit_optimizations"] if o["product_id"] == yogurt["id"])
        self.assertAlmostEqual(opt["profit_per_unit"], 3.0, places=2)  # 5.0 - 2.0
        self.assertAlmostEqual(opt["profit_margin_pct"], 60.0, places=2)  # (3/5)*100
        self.assertEqual(len(opt["strategies"]), 4)

        for strat in opt["strategies"]:
            expected_rev = round(strat["expected_units_sold"] * strat["effective_unit_price"], 2)
            self.assertAlmostEqual(strat["expected_revenue"], expected_rev, places=1)
            partner_bonus = float(strat.get("companion_gross_profit_contribution", 0.0))
            expected_net = round(
                strat["expected_gross_profit"]
                - strat["estimated_unsold_loss"]
                - strat["campaign_cost"]
                + partner_bonus,
                2,
            )
            self.assertAlmostEqual(strat["net_financial_outcome"], expected_net, places=2)

        best = max(opt["strategies"], key=lambda s: s["net_financial_outcome"])
        self.assertEqual(opt["best_strategy"], best["strategy"])

        # Combo campaign draft created & strictly pending owner approval
        self.assertGreaterEqual(mkt["drafts_created"], 1)
        self.assertTrue(all(c["approval_status"] == "pending" for c in mkt["campaigns"]))

    # ------------------------------------------------------------------
    # 13, 16 & Key Safety. Groq Failure Handling, Timeout & Key Redaction
    # ------------------------------------------------------------------
    def test_groq_failure_timeout_handling_and_api_key_safety(self) -> None:
        fake_secret = "gsk_" + "super_secret_unit_test_key_998877"
        os.environ["GROQ_API_KEY"] = fake_secret
        get_settings.cache_clear()

        # Verify secret redaction helper and /api/ai/status never leak key
        self.assertNotIn(fake_secret, redact_secrets(f"Bearer {fake_secret} error"))
        status_body = self.client.get("/api/ai/status").json()
        self.assertTrue(status_body["configured"])
        self.assertNotIn(fake_secret, json.dumps(status_body))

        # Test all Groq SDK failure modes map to structured HTTP codes cleanly
        req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")

        def _make_mock_service(exc: Exception) -> GroqService:
            def _raise(**_kwargs):
                raise exc

            mock_client = SimpleNamespace(
                chat=SimpleNamespace(completions=SimpleNamespace(create=_raise))
            )
            return GroqService(client=mock_client)

        timeout_svc = _make_mock_service(APITimeoutError(request=req))
        with self.assertRaises(Exception) as cm_to:
            timeout_svc.generate_structured_json(
                system_prompt="s",
                user_prompt="u",
                response_model=_MockSampleSchema,
            )
        self.assertEqual(cm_to.exception.status_code, 504)
        self.assertEqual(cm_to.exception.code, "GROQ_TIMEOUT")

        rl_resp = httpx.Response(429, request=req)
        with self.assertRaises(Exception) as cm_rl:
            _make_mock_service(RateLimitError("rate limited", response=rl_resp, body=None)).generate_structured_json(
                system_prompt="s",
                user_prompt="u",
                response_model=_MockSampleSchema,
            )
        self.assertEqual(cm_rl.exception.status_code, 429)

        auth_resp = httpx.Response(401, request=req)
        with self.assertRaises(Exception) as cm_auth:
            _make_mock_service(
                AuthenticationError("bad key", response=auth_resp, body=None)
            ).generate_structured_json(
                system_prompt="s",
                user_prompt="u",
                response_model=_MockSampleSchema,
            )
        self.assertEqual(cm_auth.exception.status_code, 502)

        with self.assertRaises(Exception) as cm_conn:
            _make_mock_service(APIConnectionError(request=req)).generate_structured_json(
                system_prompt="s",
                user_prompt="u",
                response_model=_MockSampleSchema,
            )
        self.assertEqual(cm_conn.exception.status_code, 502)

        bad_json_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **_k: SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(content="not-json"))],
                        usage=None,
                    )
                )
            )
        )
        with self.assertRaises(Exception) as cm_json:
            GroqService(client=bad_json_client).generate_structured_json(
                system_prompt="s",
                user_prompt="u",
                response_model=_MockSampleSchema,
            )
        self.assertEqual(cm_json.exception.status_code, 502)

        # Unconfigured Groq -> clean 503 on /api/ai/chat while agent degrades safely to python_rules
        os.environ["GROQ_API_KEY"] = ""
        get_settings.cache_clear()
        chat_unconf = self.client.post("/api/ai/chat", json={"question": "Any expiring stock?"})
        self.assertEqual(chat_unconf.status_code, 503)
        self.assertEqual(chat_unconf.json()["error"]["code"], "GROQ_NOT_CONFIGURED")

        self._create_product(sku="GRQ-FB-1", name="Fallback Yogurt", barcode="890100008001")
        inv_fallback = self.client.get("/api/agents/inventory-monitor", params={"include_ai": True})
        self.assertEqual(inv_fallback.status_code, 200)
        self.assertEqual(inv_fallback.json()["explanation_source"], "python_rules")

    # ------------------------------------------------------------------
    # 14. Invalid Inputs Validation
    # ------------------------------------------------------------------
    def test_invalid_inputs_return_structured_422(self) -> None:
        bad_products = [
            {"sku": "   ", "name": "Ok", "barcode": "890123456", "category": "Dairy", "purchase_cost": 1, "selling_price": 2},
            {"sku": "BAD2", "name": "X", "barcode": "890123456", "category": "Dairy", "purchase_cost": 1, "selling_price": 2},
            {"sku": "BAD3", "name": "Valid", "barcode": "123", "category": "Dairy", "purchase_cost": 1, "selling_price": 2},
            {"sku": "BAD4", "name": "Valid", "barcode": "890123456", "category": "Dairy", "purchase_cost": 0, "selling_price": 2},
            {"sku": "BAD5", "name": "Valid", "barcode": "890123456", "category": "Dairy", "purchase_cost": 1, "selling_price": -5},
        ]
        for payload in bad_products:
            res = self.client.post("/api/products", json=payload)
            self.assertEqual(res.status_code, 422, f"Expected 422 for {payload}")
            self.assertFalse(res.json()["success"])

        prod = self._create_product(sku="INVLD-P", name="Test Product", barcode="890100009001")
        today = date.today()
        # Future manufacturing date & expiry <= manufacturing date & negative qty
        bad_batches = [
            {"batch_number": "BAD-B1", "product_id": prod["id"], "manufacturing_date": (today + timedelta(days=2)).isoformat(), "expiry_date": (today + timedelta(days=10)).isoformat(), "quantity": 5, "purchase_cost": 1.0},
            {"batch_number": "BAD-B2", "product_id": prod["id"], "manufacturing_date": today.isoformat(), "expiry_date": today.isoformat(), "quantity": 5, "purchase_cost": 1.0},
            {"batch_number": "BAD-B3", "product_id": prod["id"], "manufacturing_date": today.isoformat(), "expiry_date": (today + timedelta(days=5)).isoformat(), "quantity": -3, "purchase_cost": 1.0},
        ]
        for payload in bad_batches:
            res = self.client.post("/api/batches", json=payload)
            self.assertEqual(res.status_code, 422, f"Expected 422 for {payload}")

        self.assertEqual(
            self.client.post("/api/ai/chat", json={"question": " "}).status_code,
            422,
        )

    # ------------------------------------------------------------------
    # 15. Unauthorized Access & Role Permissions
    # ------------------------------------------------------------------
    def test_unauthorized_access_and_role_guards(self) -> None:
        # Anonymous call to /api/auth/me must return 401
        me_anon = self.client.get("/api/auth/me")
        self.assertEqual(me_anon.status_code, 401)
        self.assertEqual(me_anon.json()["error"]["code"], "UNAUTHORIZED")

        # Register staff and owner accounts -> plain password must never be stored
        reg_staff = self.client.post(
            "/api/auth/register",
            json={
                "name": "Store Staff",
                "email": "staff@smartshelf.ai",
                "password": "StrongPassword123!",
                "role": "staff",
            },
        )
        self.assertEqual(reg_staff.status_code, 201, reg_staff.text)
        staff_token = reg_staff.json()["access_token"]

        reg_owner = self.client.post(
            "/api/auth/register",
            json={
                "name": "Shop Owner",
                "email": "owner@smartshelf.ai",
                "password": "OwnerPassword123!",
                "role": "owner",
            },
        )
        self.assertEqual(reg_owner.status_code, 201, reg_owner.text)
        owner_token = reg_owner.json()["access_token"]

        conn = create_sqlite_connection()
        try:
            stored_hashes = [r["password_hash"] for r in conn.execute("SELECT password_hash FROM Users;").fetchall()]
            for h in stored_hashes:
                self.assertTrue(h.startswith("pbkdf2_sha256$"))
                self.assertNotIn("StrongPassword123!", h)
                self.assertNotIn("OwnerPassword123!", h)
        finally:
            conn.close()

        # Wrong login password -> 401
        bad_login = self.client.post(
            "/api/auth/login",
            json={"email": "owner@smartshelf.ai", "password": "WrongPassword"},
        )
        self.assertEqual(bad_login.status_code, 401)

        # Valid login + /api/auth/me
        me_owner = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {owner_token}"})
        self.assertEqual(me_owner.status_code, 200)
        self.assertEqual(me_owner.json()["user"]["role"], "owner")

        # Tampered token rejected -> 401
        tampered = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {owner_token}tamper"})
        self.assertEqual(tampered.status_code, 401)

        # Staff role attempting owner-only approval -> 403 Forbidden
        prod = self._create_product(sku="AUTH-P1", name="Milk", barcode="890100009999")
        camp = self.client.post(
            "/api/campaigns",
            json={"title": "Owner Promo", "channel": "POS", "target_product_id": prod["id"], "discount_pct": 15.0},
        ).json()

        staff_approve = self.client.patch(
            f"/api/workflow/approvals/campaigns/{camp['id']}",
            headers={"Authorization": f"Bearer {staff_token}"},
            json={"approval_status": "approved"},
        )
        self.assertEqual(staff_approve.status_code, 403)
        self.assertEqual(staff_approve.json()["error"]["code"], "INSUFFICIENT_PERMISSIONS")

        # Owner approval succeeds -> 200
        owner_approve = self.client.patch(
            f"/api/workflow/approvals/campaigns/{camp['id']}",
            headers={"Authorization": f"Bearer {owner_token}"},
            json={"approval_status": "approved"},
        )
        self.assertEqual(owner_approve.status_code, 200)
        self.assertEqual(owner_approve.json()["approval_status"], "approved")

        # Logout clears cookie; Enable strict global auth enforcement -> anonymous protected API calls return 401
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        os.environ["REQUIRE_AUTH"] = "true"
        get_settings.cache_clear()
        with TestClient(self.app) as anon_client:
            self.assertEqual(anon_client.get("/api/products").status_code, 401)
            self.assertEqual(anon_client.post("/api/workflow/run", json={"include_ai": False}).status_code, 401)
            # Authenticated request succeeds even with REQUIRE_AUTH=true
            self.assertEqual(
                anon_client.get("/api/products", headers={"Authorization": f"Bearer {owner_token}"}).status_code,
                200,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
