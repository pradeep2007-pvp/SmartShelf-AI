"""Verification tests for Turso (libSQL) routing, config enforcement, libsql DBAPI + SQLAlchemy proxy, transactions, and export."""

from datetime import date, timedelta
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import libsql

from app import create_app
import database
from database import (
    SCHEMA_PATH,
    create_database_backup,
    db_transaction,
    export_database_to_sqlite,
    get_database_backend,
    get_database_status,
    init_db,
    list_database_tables,
    reset_sqlalchemy_engine,
    sqlalchemy_session,
)
from services import auth_service
from utils.config import get_settings
from utils.exceptions import ConflictException, DatabaseException
from utils.logging_utils import redact_secrets


class SmartShelfTursoIntegrationTests(unittest.TestCase):
    """Tests Turso configuration enforcement, libsql + SQLAlchemy execution, CRUD, rollbacks, and SQLite export."""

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
                "DATABASE_DOWNLOAD_TOKEN",
            )
        }
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_turso_"))
        self.sim_turso_path = self.tmp_dir / "sim_turso.db"
        self.local_fallback_path = self.tmp_dir / "should_never_exist.db"

        os.environ["ENVIRONMENT"] = "production"
        os.environ["DATABASE_URL"] = f"sqlite:///{self.local_fallback_path.as_posix()}"
        os.environ["SEMANTIC_INDEX_PATH"] = str(self.tmp_dir / "turso.faiss")
        os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "false"
        os.environ["ALERT_SCHEDULER_ENABLED"] = "false"
        os.environ["REQUIRE_AUTH"] = "false"
        os.environ["DATABASE_DOWNLOAD_TOKEN"] = "admintesttoken123"
        os.environ.pop("TURSO_DATABASE_URL", None)
        os.environ.pop("TURSO_AUTH_TOKEN", None)
        get_settings.cache_clear()
        auth_service.reset_login_rate_limiter()
        reset_sqlalchemy_engine()

    def tearDown(self) -> None:
        auth_service.reset_login_rate_limiter()
        reset_sqlalchemy_engine()
        for key, prev in self._orig_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _seed_existing_turso_db(self) -> None:
        """Seeds a real libsql DB with all 16 tables + baseline records matching smartshelf-prod."""
        raw = libsql.connect(str(self.sim_turso_path))
        try:
            schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
            raw.executescript(schema_sql)
            raw.execute(
                """
                INSERT INTO Products (sku, name, barcode, category, description, aisle, purchase_cost, selling_price, low_stock_threshold)
                VALUES ('SKU-678909', 'deserts', '678909', 'Bakery', '', 'Unassigned', 100.0, 200.0, 15);
                """
            )
            raw.execute(
                """
                INSERT INTO Alerts (product_id, batch_id, category, severity, message, is_read, archived)
                VALUES (1, NULL, 'low_stock', 'orange', 'Existing low stock alert', 0, 0);
                """
            )
            raw.execute(
                """
                INSERT INTO Daily_Inventory_Summaries (summary_date, total_products, summary_text)
                VALUES ('2026-12-07', 1, 'Existing daily inventory summary');
                """
            )
            raw.commit()
        finally:
            raw.close()

    def test_production_requires_turso_credentials_without_sqlite_fallback(self) -> None:
        with self.assertRaises(DatabaseException) as ctx:
            get_database_backend()
        self.assertIn("TURSO_DATABASE_URL", ctx.exception.message)
        self.assertFalse(self.local_fallback_path.exists())

        status = get_database_status()
        self.assertEqual(status["backend"], "unconfigured")
        self.assertFalse(status["connected"])

        # Verify uppercase ENVIRONMENT=PRODUCTION is also treated as production
        os.environ["ENVIRONMENT"] = "PRODUCTION"
        os.environ.pop("TURSO_DATABASE_URL", None)
        get_settings.cache_clear()
        with self.assertRaises(DatabaseException):
            get_database_backend()
        self.assertFalse(self.local_fallback_path.exists())

        # Setting URL without token must also fail explicitly
        os.environ["TURSO_DATABASE_URL"] = "libsql://smartshelf-prod-pradeepdimmiti.aws-ap-south-1.turso.io"
        get_settings.cache_clear()
        with self.assertRaises(DatabaseException) as ctx2:
            get_database_backend()
        self.assertIn("TURSO_AUTH_TOKEN", ctx2.exception.message)
        self.assertFalse(self.local_fallback_path.exists())

    def test_turso_token_redacted_from_logs(self) -> None:
        secret_tok = "eyJhbGciOiJFZERTQSIsInR5cCI6IkpXVCJ9.eyJhIjoxfQ.signaturepart"
        os.environ["TURSO_DATABASE_URL"] = "libsql://smartshelf-prod-pradeepdimmiti.aws-ap-south-1.turso.io"
        os.environ["TURSO_AUTH_TOKEN"] = secret_tok
        get_settings.cache_clear()

        redacted = redact_secrets(f"Connecting with turso_auth_token={secret_tok} and Bearer {secret_tok}")
        self.assertNotIn(secret_tok, redacted)
        self.assertIn("[REDACTED]", redacted)

    def test_end_to_end_turso_libsql_crud_transactions_and_backup(self) -> None:
        self._seed_existing_turso_db()

        expected_url = "libsql://smartshelf-prod-pradeepdimmiti.aws-ap-south-1.turso.io"
        expected_token = "turso_test_token_value_123456"
        os.environ["TURSO_DATABASE_URL"] = expected_url
        os.environ["TURSO_AUTH_TOKEN"] = expected_token
        get_settings.cache_clear()
        reset_sqlalchemy_engine()

        seen_connect_args: list[tuple[str, str]] = []
        real_libsql_connect = libsql.connect

        def fake_turso_connect(*args, **kwargs):
            db_arg = kwargs.get("database") if "database" in kwargs else args[0]
            tok_arg = kwargs.get("auth_token", "")
            seen_connect_args.append((db_arg, tok_arg))
            return real_libsql_connect(str(self.sim_turso_path))

        with patch.object(database.libsql, "connect", side_effect=fake_turso_connect):
            # Ensure production mode does NOT open local smartshelf.db via sqlite3.connect
            orig_sqlite_connect = sqlite3.connect
            local_db_opens: list[str] = []

            def guarded_sqlite_connect(target, *a, **kw):
                if str(Path(str(target)).name) == "should_never_exist.db":
                    local_db_opens.append(str(target))
                return orig_sqlite_connect(target, *a, **kw)

            with patch.object(database.sqlite3, "connect", side_effect=guarded_sqlite_connect):
                self.assertEqual(get_database_backend(), "turso")
                init_db()
                self.assertEqual(len(local_db_opens), 0)
                self.assertFalse(self.local_fallback_path.exists())
                self.assertEqual(len(list_database_tables()), 27)
                self.assertTrue(all(u == expected_url and t == expected_token for u, t in seen_connect_args))

                with TestClient(create_app()) as client:
                    # 1. Health & /api/db/tables reflect Turso + existing seeded records
                    h = client.get("/health")
                    self.assertEqual(h.status_code, 200)
                    self.assertEqual(h.json()["database"], "connected")
                    self.assertEqual(h.json()["database_backend"], "turso")
                    self.assertEqual(
                        h.json()["database_host"],
                        "smartshelf-prod-pradeepdimmiti.aws-ap-south-1.turso.io",
                    )
                    self.assertEqual(h.json()["tables_count"], 27)

                    tbls = client.get("/api/db/tables")
                    self.assertEqual(tbls.status_code, 200)
                    self.assertEqual(tbls.json()["database_backend"], "turso")
                    self.assertEqual(
                        tbls.json()["database_host"],
                        "smartshelf-prod-pradeepdimmiti.aws-ap-south-1.turso.io",
                    )
                    self.assertEqual(tbls.json()["row_counts"]["Products"], 1)
                    self.assertEqual(tbls.json()["row_counts"]["Alerts"], 1)
                    self.assertGreaterEqual(
                        tbls.json()["row_counts"]["Daily_Inventory_Summaries"], 1
                    )

                    # 2. Existing product preserved and readable
                    existing = client.get("/api/products")
                    self.assertEqual(existing.status_code, 200)
                    self.assertEqual(existing.json()[0]["sku"], "SKU-678909")

                    # 3. Supplier + Product CRUD through SQLAlchemy ORM -> libsql proxy
                    sup = client.post(
                        "/api/suppliers",
                        json={"name": "Turso Farms", "email": "farms@turso.test"},
                    )
                    self.assertEqual(sup.status_code, 201, sup.text)
                    sup_id = sup.json()["id"]

                    p_new = client.post(
                        "/api/products",
                        json={
                            "sku": "TURSO-01",
                            "name": "Turso Greek Yogurt",
                            "barcode": "890111222333",
                            "category": "Dairy",
                            "supplier_id": sup_id,
                            "purchase_cost": 2.5,
                            "selling_price": 5.0,
                            "low_stock_threshold": 10,
                        },
                    )
                    self.assertEqual(p_new.status_code, 201, p_new.text)
                    prod_id = p_new.json()["id"]

                    # Duplicate barcode/SKU triggers translated ConflictException (409)
                    dup = client.post(
                        "/api/products",
                        json={
                            "sku": "TURSO-01",
                            "name": "Dup",
                            "barcode": "890111222333",
                            "category": "Dairy",
                            "purchase_cost": 2.5,
                            "selling_price": 5.0,
                        },
                    )
                    self.assertEqual(dup.status_code, 409)

                    # Update product
                    upd = client.put(
                        f"/api/products/{prod_id}",
                        json={
                            "sku": "TURSO-01",
                            "name": "Turso Organic Yogurt",
                            "barcode": "890111222333",
                            "category": "Dairy",
                            "supplier_id": sup_id,
                            "purchase_cost": 2.5,
                            "selling_price": 5.5,
                            "low_stock_threshold": 10,
                        },
                    )
                    self.assertEqual(upd.status_code, 200)
                    self.assertEqual(upd.json()["name"], "Turso Organic Yogurt")

                    # 4. Batch + Sales FEFO creation & retrieval
                    b = client.post(
                        "/api/batches",
                        json={
                            "product_id": prod_id,
                            "batch_number": "TUR-B1",
                            "supplier_id": sup_id,
                            "manufacturing_date": (date.today() - timedelta(days=2)).isoformat(),
                            "expiry_date": (date.today() + timedelta(days=10)).isoformat(),
                            "quantity": 20,
                            "purchase_cost": 2.5,
                        },
                    )
                    self.assertEqual(b.status_code, 201, b.text)

                    sale = client.post(
                        "/api/sales",
                        json={
                            "invoice_number": "INV-TURSO-01",
                            "items": [{"product_id": prod_id, "quantity": 3, "unit_price": 5.5}],
                        },
                    )
                    self.assertEqual(sale.status_code, 201, sale.text)
                    sales_list = client.get("/api/sales")
                    self.assertEqual(sales_list.status_code, 200)
                    self.assertEqual(sales_list.json()[0]["invoice_number"], "INV-TURSO-01")

                    # Dashboard inventory endpoint reads live Turso rows
                    inv = client.get("/api/stock/inventory")
                    self.assertEqual(inv.status_code, 200)
                    yogurt_inv = next(r for r in inv.json() if r["product_id"] == prod_id)
                    self.assertEqual(yogurt_inv["total_stock"], 17)

                    # 5. Transaction rollback test on db_transaction()
                    with self.assertRaises(RuntimeError):
                        with db_transaction() as conn:
                            conn.execute(
                                "INSERT INTO Suppliers (name) VALUES (?);",
                                ("Should Rollback Supplier",),
                            )
                            raise RuntimeError("Force rollback")
                    sups_after = client.get("/api/suppliers").json()
                    self.assertEqual([s["name"] for s in sups_after], ["Turso Farms"])

                    # 6. Product deletion works for unreferenced product
                    p_temp = client.post(
                        "/api/products",
                        json={
                            "sku": "TURSO-DEL",
                            "name": "Temp Delete Item",
                            "barcode": "890999888777",
                            "category": "Snacks",
                            "purchase_cost": 1.0,
                            "selling_price": 2.0,
                        },
                    ).json()
                    self.assertEqual(client.delete(f"/api/products/{p_temp['id']}").status_code, 200)
                    self.assertEqual(client.get(f"/api/products/{p_temp['id']}").status_code, 404)

                    # 7. Turso export/download produces a valid SQLite file with all rows intact
                    owner = client.post(
                        "/api/auth/register",
                        json={
                            "name": "Turso Owner",
                            "email": "owner@turso.test",
                            "password": "OwnerPassword1",
                            "role": "owner",
                        },
                    )
                    self.assertEqual(owner.status_code, 201, owner.text)
                    owner_token = owner.json()["access_token"]

                    dl = client.get(
                        "/api/db/download",
                        headers={"Authorization": f"Bearer {owner_token}"},
                    )
                    self.assertEqual(dl.status_code, 200)
                    self.assertTrue(dl.content.startswith(b"SQLite format 3\x00"))

                    exported_file = self.tmp_dir / "exported_from_turso.db"
                    exported_file.write_bytes(dl.content)
                    check_conn = orig_sqlite_connect(str(exported_file))
                    try:
                        self.assertEqual(check_conn.execute("PRAGMA integrity_check;").fetchone()[0], "ok")
                        self.assertEqual(check_conn.execute("SELECT COUNT(*) FROM Products;").fetchone()[0], 2)
                        self.assertEqual(check_conn.execute("SELECT COUNT(*) FROM Sales;").fetchone()[0], 1)
                    finally:
                        check_conn.close()

                    # Admin download + non-empty restore guard
                    admin_dl = client.get(
                        "/admin/download-database",
                        headers={"X-Download-Token": "admintesttoken123"},
                    )
                    self.assertEqual(admin_dl.status_code, 200)
                    admin_restore = client.post(
                        "/admin/restore-database",
                        headers={"X-Download-Token": "admintesttoken123"},
                        content=dl.content,
                    )
                    self.assertEqual(admin_restore.status_code, 409)

                    self.assertEqual(len(local_db_opens), 0)
                    self.assertFalse(self.local_fallback_path.exists())


if __name__ == "__main__":
    unittest.main()
