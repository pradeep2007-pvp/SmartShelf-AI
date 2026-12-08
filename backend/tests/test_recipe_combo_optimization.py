"""Comprehensive tests for Expiry-Based Recipe Combo Optimization on SQLite and Turso."""

from __future__ import annotations

from datetime import date, timedelta
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import libsql

from app import create_app
import database
from database import (
    SCHEMA_PATH,
    db_transaction,
    get_database_backend,
    init_db,
    list_database_tables,
    reset_sqlalchemy_engine,
)
from services import auth_service
from utils.config import get_settings


class RecipeComboOptimizationTests(unittest.TestCase):
    """Covers Recipe CRUD, expiry windows, Scenario A/B math, lifecycle guards, roles, and Turso."""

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
            )
        }
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_recipe_"))
        self.db_path = self.tmp_dir / "recipe_test.db"

        os.environ["ENVIRONMENT"] = "development"
        os.environ["DATABASE_URL"] = f"sqlite:///{self.db_path.as_posix()}"
        os.environ["SEMANTIC_INDEX_PATH"] = str(self.tmp_dir / "recipe.faiss")
        os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "false"
        os.environ["ALERT_SCHEDULER_ENABLED"] = "false"
        os.environ["REQUIRE_AUTH"] = "false"
        os.environ.pop("TURSO_DATABASE_URL", None)
        os.environ.pop("TURSO_AUTH_TOKEN", None)
        get_settings.cache_clear()
        reset_sqlalchemy_engine()
        init_db()

    def tearDown(self) -> None:
        reset_sqlalchemy_engine()
        for key, value in self._orig_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_settings.cache_clear()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _seed_products_and_batches(self) -> dict[str, int]:
        today = date.today()
        mfg = (today - timedelta(days=10)).isoformat()
        d_expired = (today - timedelta(days=2)).isoformat()
        d_1d = (today + timedelta(days=1)).isoformat()
        d_2d = (today + timedelta(days=2)).isoformat()
        d_5d = (today + timedelta(days=5)).isoformat()
        d_20d = (today + timedelta(days=20)).isoformat()

        with db_transaction() as conn:
            products = [
                ("MILK-01", "Whole Milk", "8900001001", "Dairy", 35.0, 60.0),
                ("FLOUR-01", "Pastry Flour", "8900001002", "Bakery", 30.0, 55.0),
                ("SUGAR-01", "Cane Sugar", "8900001003", "Pantry", 25.0, 48.0),
                ("HONEY-01", "Organic Honey", "8900001004", "Pantry", 90.0, 150.0),
                ("CREAM-01", "Whipping Cream", "8900001005", "Dairy", 40.0, 75.0),
                ("LOWM-01", "Low Margin Bread", "8900001006", "Bakery", 49.0, 50.0),
                ("JAM-01", "Berry Jam", "8900001007", "Pantry", 60.0, 110.0),
            ]
            ids: dict[str, int] = {}
            for sku, name, barcode, cat, cost, price in products:
                cur = conn.execute(
                    """
                    INSERT INTO Products (sku, name, barcode, category, purchase_cost, selling_price, low_stock_threshold)
                    VALUES (?, ?, ?, ?, ?, ?, 5);
                    """,
                    (sku, name, barcode, cat, cost, price),
                )
                ids[sku] = int(cur.lastrowid)

            # Whole Milk: 2 EXPIRED units + 6 units expiring in 1 day
            conn.execute(
                "INSERT INTO Batches (product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date) VALUES (?, ?, ?, ?, ?, ?);",
                (ids["MILK-01"], "MILK-EXP", 2, 35.0, mfg, d_expired),
            )
            conn.execute(
                "INSERT INTO Batches (product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date) VALUES (?, ?, ?, ?, ?, ?);",
                (ids["MILK-01"], "MILK-1D", 6, 35.0, mfg, d_1d),
            )
            # Pastry Flour: plenty, 20d
            conn.execute(
                "INSERT INTO Batches (product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date) VALUES (?, ?, ?, ?, ?, ?);",
                (ids["FLOUR-01"], "FLOUR-20D", 10, 30.0, mfg, d_20d),
            )
            # Cane Sugar: 0 stock initially (forces alt usage when approved)
            # Organic Honey: plenty, 20d
            conn.execute(
                "INSERT INTO Batches (product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date) VALUES (?, ?, ?, ?, ?, ?);",
                (ids["HONEY-01"], "HONEY-20D", 8, 90.0, mfg, d_20d),
            )
            # Whipping Cream: expires in 2d
            conn.execute(
                "INSERT INTO Batches (product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date) VALUES (?, ?, ?, ?, ?, ?);",
                (ids["CREAM-01"], "CREAM-2D", 5, 40.0, mfg, d_2d),
            )
            # Low margin bread expiring in 5d, Berry Jam in 1d
            conn.execute(
                "INSERT INTO Batches (product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date) VALUES (?, ?, ?, ?, ?, ?);",
                (ids["LOWM-01"], "BREAD-5D", 5, 49.0, mfg, d_5d),
            )
            conn.execute(
                "INSERT INTO Batches (product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date) VALUES (?, ?, ?, ?, ?, ?);",
                (ids["JAM-01"], "JAM-1D", 4, 60.0, mfg, d_1d),
            )
        return ids

    def test_recipe_crud_ingredient_management_and_alternatives(self) -> None:
        ids = self._seed_products_and_batches()
        with TestClient(create_app()) as client:
            # Create recipe
            created = client.post(
                "/api/recipes",
                json={
                    "name": "Artisan Sponge Cake",
                    "description": "Bakery house sponge cake kit",
                    "preparation_instructions": "Whisk milk, flour, sweetener, bake 25 min.",
                    "ingredients": [
                        {
                            "product_id": ids["MILK-01"],
                            "required_quantity": 1,
                            "unit": "liters",
                        },
                        {
                            "product_id": ids["FLOUR-01"],
                            "required_quantity": 1,
                            "unit": "kg",
                        },
                    ],
                },
            )
            self.assertEqual(created.status_code, 201, created.text)
            recipe = created.json()
            rid = recipe["id"]
            self.assertEqual(recipe["ingredient_count"], 2)

            # Add Sugar with unapproved Honey alternative first
            added_ing = client.post(
                f"/api/recipes/{rid}/ingredients",
                json={
                    "product_id": ids["SUGAR-01"],
                    "required_quantity": 1,
                    "unit": "kg",
                    "alternatives": [
                        {"alternative_product_id": ids["HONEY-01"], "approved": False}
                    ],
                },
            )
            self.assertEqual(added_ing.status_code, 201)
            sugar_ing = [i for i in added_ing.json()["ingredients"] if i["product_id"] == ids["SUGAR-01"]][0]
            self.assertFalse(sugar_ing["is_available"])
            alt_id = sugar_ing["alternatives"][0]["id"]

            # Approve Honey alternative -> Sugar slot becomes available
            toggled = client.patch(
                f"/api/recipes/{rid}/ingredients/{sugar_ing['id']}/alternatives/{alt_id}",
                json={"approved": True},
            )
            self.assertEqual(toggled.status_code, 200)
            sugar_after = [i for i in toggled.json()["ingredients"] if i["product_id"] == ids["SUGAR-01"]][0]
            self.assertTrue(sugar_after["is_available"])

            # Update recipe metadata
            upd = client.put(
                f"/api/recipes/{rid}",
                json={"name": "Classic Sponge Cake", "description": "Updated cake kit"},
            )
            self.assertEqual(upd.status_code, 200)
            self.assertEqual(upd.json()["name"], "Classic Sponge Cake")

            # Add & remove optional Cream ingredient
            add_opt = client.post(
                f"/api/recipes/{rid}/ingredients",
                json={
                    "product_id": ids["CREAM-01"],
                    "required_quantity": 1,
                    "unit": "packs",
                    "is_optional": True,
                },
            )
            self.assertEqual(add_opt.status_code, 201)
            cream_ing = [i for i in add_opt.json()["ingredients"] if i["product_id"] == ids["CREAM-01"]][0]

            rem_opt = client.delete(f"/api/recipes/{rid}/ingredients/{cream_ing['id']}")
            self.assertEqual(rem_opt.status_code, 200)
            self.assertEqual(rem_opt.json()["ingredient_count"], 3)

            # List & Get details
            lst = client.get("/api/recipes")
            self.assertEqual(lst.status_code, 200)
            self.assertEqual(len(lst.json()["recipes"]), 1)

            detail = client.get(f"/api/recipes/{rid}")
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.json()["id"], rid)

            # Delete recipe
            deleted = client.delete(f"/api/recipes/{rid}")
            self.assertEqual(deleted.status_code, 200)
            self.assertTrue(deleted.json()["deleted"])

    def test_optimization_excludes_expired_respects_alternatives_and_scenario_math(self) -> None:
        ids = self._seed_products_and_batches()
        with TestClient(create_app()) as client:
            # 1) Recipe where Sugar has NO stock and Honey is UNAPPROVED -> must warn and produce 0 combos
            r1 = client.post(
                "/api/recipes",
                json={
                    "name": "Cake With Missing Sweetener",
                    "ingredients": [
                        {"product_id": ids["MILK-01"], "required_quantity": 1, "unit": "liters"},
                        {
                            "product_id": ids["SUGAR-01"],
                            "required_quantity": 1,
                            "unit": "kg",
                            "alternatives": [
                                {"alternative_product_id": ids["HONEY-01"], "approved": False}
                            ],
                        },
                    ],
                },
            ).json()

            opt_blocked = client.post(
                "/api/recipes/combos/optimize",
                json={"expiry_window_days": 3, "include_ai": False},
            )
            self.assertEqual(opt_blocked.status_code, 200)
            self.assertEqual(opt_blocked.json()["generated_combos_count"], 0)
            self.assertEqual(len(opt_blocked.json()["warnings"]), 1)

            # Approve Honey alternative -> combo becomes feasible using non-expired MILK-1D + HONEY-20D
            sugar_ing = [i for i in r1["ingredients"] if i["product_id"] == ids["SUGAR-01"]][0]
            alt_id = sugar_ing["alternatives"][0]["id"]
            client.patch(
                f"/api/recipes/{r1['id']}/ingredients/{sugar_ing['id']}/alternatives/{alt_id}",
                json={"approved": True},
            )

            opt_ok = client.post(
                "/api/recipes/combos/optimize",
                json={"expiry_window_days": 1, "include_ai": False},
            )
            self.assertEqual(opt_ok.status_code, 200)
            data = opt_ok.json()
            self.assertEqual(data["generated_combos_count"], 1)
            combo = data["combos"][0]

            # Never recommend expired MILK-EXP batch!
            milk_item = [it for it in combo["items"] if it["product_id"] == ids["MILK-01"]][0]
            self.assertEqual(milk_item["batch_number"], "MILK-1D")
            self.assertTrue(milk_item["sell_allowed"])
            self.assertGreaterEqual(milk_item["remaining_days"], 0)

            # Low sales history -> honestly labeled low confidence
            self.assertEqual(combo["confidence_level"], "low")
            # Scenario A vs B positive net benefit & positive combo unit profit
            self.assertGreater(combo["combo_profit"], 0)
            self.assertGreater(combo["incremental_benefit"], 0)
            self.assertEqual(combo["status"], "Recommended")

            # Price editing validates > total_cost and updates financial calculations
            bad_edit = client.put(
                f"/api/recipes/combos/{combo['id']}",
                json={"suggested_price": combo["total_cost"]},
            )
            self.assertEqual(bad_edit.status_code, 400)

            new_price = round(combo["normal_price"] * 0.90, 2)
            good_edit = client.put(
                f"/api/recipes/combos/{combo['id']}",
                json={"suggested_price": new_price, "combo_name": "Updated Sweet Milk Combo"},
            )
            self.assertEqual(good_edit.status_code, 200)
            self.assertEqual(good_edit.json()["suggested_price"], new_price)
            self.assertEqual(good_edit.json()["combo_name"], "Updated Sweet Milk Combo")

            # Activation requires prior owner/manager approval
            premature_act = client.patch(
                f"/api/recipes/combos/{combo['id']}/status",
                json={"status": "Active"},
            )
            self.assertEqual(premature_act.status_code, 409)

            approved = client.patch(
                f"/api/recipes/combos/{combo['id']}/status",
                json={"status": "Approved"},
            )
            self.assertEqual(approved.status_code, 200)
            self.assertEqual(approved.json()["status"], "Approved")

            activated = client.patch(
                f"/api/recipes/combos/{combo['id']}/status",
                json={"status": "Active"},
            )
            self.assertEqual(activated.status_code, 200)
            self.assertEqual(activated.json()["status"], "Active")

            # Expire batch behind active combo -> listing auto-marks combo Expired and blocks re-approval
            with db_transaction() as conn:
                conn.execute(
                    "UPDATE Batches SET expiry_date = ? WHERE batch_number = 'MILK-1D';",
                    ((date.today() - timedelta(days=1)).isoformat(),),
                )

            refreshed = client.get(f"/api/recipes/combos/{combo['id']}")
            self.assertEqual(refreshed.status_code, 200)
            self.assertEqual(refreshed.json()["status"], "Expired")

            retry_approve = client.patch(
                f"/api/recipes/combos/{combo['id']}/status",
                json={"status": "Approved"},
            )
            self.assertEqual(retry_approve.status_code, 409)

    def test_role_permissions_and_market_basket_separation(self) -> None:
        ids = self._seed_products_and_batches()
        with TestClient(create_app()) as client:
            client.post(
                "/api/recipes",
                json={
                    "name": "Creamy Milk Mix",
                    "ingredients": [
                        {"product_id": ids["MILK-01"], "required_quantity": 1, "unit": "liters"},
                        {"product_id": ids["FLOUR-01"], "required_quantity": 1, "unit": "kg"},
                    ],
                },
            )
            opt = client.post(
                "/api/recipes/combos/optimize",
                json={"expiry_window_days": 3, "include_ai": True},
            )
            self.assertEqual(opt.status_code, 200)
            combo_id = opt.json()["combos"][0]["id"]

            # Register real staff and manager users so DB FK and role checks apply cleanly
            staff_res = auth_service.register_user(
                name="Recipe Staff",
                email="staff@smartshelf.local",
                password="Password123!",
                role="staff",
            )
            mgr_res = auth_service.register_user(
                name="Recipe Manager",
                email="mgr@smartshelf.local",
                password="Password123!",
                role="manager",
            )
            staff_tok = staff_res["access_token"]
            mgr_tok = mgr_res["access_token"]
            mgr_id = mgr_res["user"]["id"]

            r_staff = client.patch(
                f"/api/recipes/combos/{combo_id}/status",
                json={"status": "Approved"},
                headers={"Authorization": f"Bearer {staff_tok}"},
            )
            self.assertEqual(r_staff.status_code, 403)

            r_mgr = client.patch(
                f"/api/recipes/combos/{combo_id}/status",
                json={"status": "Approved"},
                headers={"Authorization": f"Bearer {mgr_tok}"},
            )
            self.assertEqual(r_mgr.status_code, 200)
            self.assertEqual(r_mgr.json()["approved_by"], mgr_id)

            # Market Basket Analysis endpoint remains intact and independent of Recipes DB
            mba = client.post(
                "/api/agents/sales-marketing/analyze",
                json={"include_ai": False, "create_draft_campaigns": False},
            )
            self.assertEqual(mba.status_code, 200)
            self.assertIsInstance(mba.json(), dict)

    def test_turso_non_destructive_upgrade_from_16_to_21_tables_and_persistence(self) -> None:
        sim_turso_path = self.tmp_dir / "turso_upgrade.db"
        raw_schema = SCHEMA_PATH.read_text(encoding="utf-8")
        marker = "-- Expiry-Based Recipe Pairing & Combo Optimization Tables"
        old_16_schema = raw_schema.split(marker)[0]

        # Pre-seed an existing 16-table Turso DB with an existing Product & Batch
        conn = libsql.connect(str(sim_turso_path))
        conn.executescript(old_16_schema)
        mfg = (date.today() - timedelta(days=5)).isoformat()
        exp_1d = (date.today() + timedelta(days=1)).isoformat()
        exp_15d = (date.today() + timedelta(days=15)).isoformat()
        conn.execute(
            "INSERT INTO Products (sku, name, barcode, category, purchase_cost, selling_price) VALUES ('T-MILK', 'Turso Milk', '890999001', 'Dairy', 30, 55);"
        )
        conn.execute(
            "INSERT INTO Products (sku, name, barcode, category, purchase_cost, selling_price) VALUES ('T-FLOUR', 'Turso Flour', '890999002', 'Bakery', 25, 45);"
        )
        conn.execute(
            "INSERT INTO Batches (product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date) VALUES (1, 'TM-1', 5, 30, ?, ?);",
            (mfg, exp_1d),
        )
        conn.execute(
            "INSERT INTO Batches (product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date) VALUES (2, 'TF-1', 5, 25, ?, ?);",
            (mfg, exp_15d),
        )
        conn.commit()
        conn.close()

        os.environ["ENVIRONMENT"] = "production"
        os.environ["TURSO_DATABASE_URL"] = "libsql://smartshelf-prod-pradeepdimmiti.aws-ap-south-1.turso.io"
        os.environ["TURSO_AUTH_TOKEN"] = "turso_recipe_test_token_123"
        get_settings.cache_clear()
        reset_sqlalchemy_engine()

        real_libsql_connect = libsql.connect

        def fake_turso_connect(*args, **kwargs):
            return real_libsql_connect(str(sim_turso_path))

        with patch.object(database.libsql, "connect", side_effect=fake_turso_connect):
            self.assertEqual(get_database_backend(), "turso")
            init_db()
            tables = set(list_database_tables())
            self.assertEqual(len(tables), 27)
            self.assertTrue(
                {
                    "Recipes",
                    "Recipe_Ingredients",
                    "Recipe_Ingredient_Alternatives",
                    "Recipe_Combos",
                    "Recipe_Combo_Items",
                    "ML_Model_Versions",
                    "Document_Import_Jobs",
                    "Document_Field_Mappings",
                    "Product_Import_Rows",
                    "Workflow_Jobs",
                    "Workflow_Job_Stages",
                }.issubset(tables)
            )

            # Verify existing Products & Batches were preserved non-destructively
            with db_transaction() as tx:
                prod_count = tx.execute("SELECT COUNT(*) FROM Products;").fetchone()[0]
                self.assertEqual(prod_count, 2)

            with TestClient(create_app()) as client:
                c = client.post(
                    "/api/recipes",
                    json={
                        "name": "Turso Bakery Bundle",
                        "ingredients": [
                            {"product_id": 1, "required_quantity": 1, "unit": "L"},
                            {"product_id": 2, "required_quantity": 1, "unit": "kg"},
                        ],
                    },
                )
                self.assertEqual(c.status_code, 201)

                opt = client.post(
                    "/api/recipes/combos/optimize",
                    json={"expiry_window_days": 3, "include_ai": False},
                )
                self.assertEqual(opt.status_code, 200)
                self.assertEqual(opt.json()["generated_combos_count"], 1)

                dash = client.get("/api/recipes/dashboard?expiry_window_days=3")
                self.assertEqual(dash.status_code, 200)
                self.assertEqual(dash.json()["summary"]["recommended_combos_count"], 1)
