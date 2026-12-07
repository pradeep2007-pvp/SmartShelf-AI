"""Automated SQLite3 + SQLAlchemy verification tests for SmartShelf AI."""

from datetime import date, timedelta
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app import create_app
from database import (
    Base,
    check_database_health,
    create_database_backup,
    get_sqlite_db_path,
    get_sqlalchemy_database_url,
    init_db,
    list_database_tables,
    reset_sqlalchemy_engine,
    sqlalchemy_session,
)
from models import Alert, Batch, Product, Supplier
from services import auth_service
from utils.config import get_settings


class SmartShelfSQLiteSQLAlchemyTests(unittest.TestCase):
    """Covers SQLite3 + SQLAlchemy connection, tables, CRUD, FKs, persistence, and backups."""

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
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_sa_"))
        self.db_path = self.tmp_dir / "smartshelf.db"
        self.faiss_path = self.tmp_dir / "sa.faiss"

        os.environ["DATABASE_URL"] = f"sqlite:///{self.db_path.as_posix()}"
        os.environ["SEMANTIC_INDEX_PATH"] = str(self.faiss_path)
        os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "false"
        os.environ["ALERT_SCHEDULER_ENABLED"] = "false"
        os.environ["REQUIRE_AUTH"] = "false"
        get_settings.cache_clear()
        auth_service.reset_login_rate_limiter()
        reset_sqlalchemy_engine()

        init_db()
        self.app = create_app()
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        auth_service.reset_login_rate_limiter()
        reset_sqlalchemy_engine()
        for key, prev in self._orig_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # 1. Database connection & absolute default path check
    def test_database_connection_and_default_path_resolution(self) -> None:
        self.assertTrue(check_database_health())
        self.assertEqual(get_sqlite_db_path(), self.db_path.resolve())
        self.assertTrue(get_sqlalchemy_database_url().startswith("sqlite:///"))

        with sqlalchemy_session() as db:
            fk_enabled = db.execute(text("PRAGMA foreign_keys;")).scalar()
            journal_mode = db.execute(text("PRAGMA journal_mode;")).scalar()
            self.assertEqual(fk_enabled, 1)
            self.assertEqual(str(journal_mode).lower(), "wal")

        # Verify default DATABASE_URL points to dedicated absolute database/smartshelf.db
        prev_url = os.environ.pop("DATABASE_URL", None)
        try:
            get_settings.cache_clear()
            reset_sqlalchemy_engine()
            default_path = get_sqlite_db_path()
            self.assertTrue(default_path.is_absolute())
            self.assertEqual(default_path.name, "smartshelf.db")
            self.assertEqual(default_path.parent.name, "database")
        finally:
            if prev_url is not None:
                os.environ["DATABASE_URL"] = prev_url
            get_settings.cache_clear()
            reset_sqlalchemy_engine()

    # 2. Automatic table creation & non-destructive startup idempotency
    def test_automatic_table_creation_preserves_existing_records(self) -> None:
        tables = set(list_database_tables())
        expected_orm_tables = set(Base.metadata.tables.keys())
        self.assertEqual(len(expected_orm_tables), 16)
        self.assertTrue(expected_orm_tables.issubset(tables))

        # Insert a record, then re-run init_db() + restart FastAPI lifespan
        created = self.client.post(
            "/api/products",
            json={
                "sku": "INIT-KEEP-01",
                "name": "Existing Organic Milk",
                "barcode": "890111000001",
                "category": "Dairy",
                "purchase_cost": 2.0,
                "selling_price": 4.0,
                "low_stock_threshold": 5,
            },
        )
        self.assertEqual(created.status_code, 201, created.text)

        init_db()
        with TestClient(create_app()) as restarted_client:
            fetched = restarted_client.get(f"/api/products/{created.json()['id']}")
            self.assertEqual(fetched.status_code, 200)
            self.assertEqual(fetched.json()["name"], "Existing Organic Milk")

    # 3, 4, 5, 6. Product CRUD + Search via FastAPI & SQLAlchemy verification
    def test_product_crud_and_search_with_sqlalchemy(self) -> None:
        sup = self.client.post(
            "/api/suppliers",
            json={"name": "FreshDairy Co", "email": "orders@freshdairy.test"},
        )
        self.assertEqual(sup.status_code, 201, sup.text)
        supplier_id = sup.json()["id"]

        # Create
        p1 = self.client.post(
            "/api/products",
            json={
                "sku": "SA-MILK-01",
                "name": "Whole Milk 1L",
                "barcode": "890111000101",
                "category": "Dairy",
                "supplier_id": supplier_id,
                "description": "Farm fresh whole milk",
                "purchase_cost": 1.8,
                "selling_price": 3.5,
                "low_stock_threshold": 10,
            },
        )
        self.assertEqual(p1.status_code, 201, p1.text)
        prod_id = p1.json()["id"]
        self.assertEqual(p1.json()["supplier_id"], supplier_id)

        p2 = self.client.post(
            "/api/products",
            json={
                "sku": "SA-BREAD-01",
                "name": "Sourdough Loaf",
                "barcode": "890111000102",
                "category": "Bakery",
                "purchase_cost": 1.5,
                "selling_price": 4.2,
                "low_stock_threshold": 6,
            },
        )
        self.assertEqual(p2.status_code, 201, p2.text)

        # Verify persisted directly in SQLite via SQLAlchemy ORM
        with sqlalchemy_session() as db:
            orm_prod = db.scalar(select(Product).where(Product.id == prod_id))
            self.assertIsNotNone(orm_prod)
            self.assertEqual(orm_prod.sku, "SA-MILK-01")

        # Read all & search
        all_res = self.client.get("/api/products")
        self.assertEqual(all_res.status_code, 200)
        self.assertEqual(len(all_res.json()), 2)

        search_res = self.client.get("/api/products", params={"search": "Sourdough"})
        self.assertEqual(search_res.status_code, 200)
        self.assertEqual([item["sku"] for item in search_res.json()], ["SA-BREAD-01"])

        cat_res = self.client.get("/api/products", params={"category": "Dairy"})
        self.assertEqual(cat_res.status_code, 200)
        self.assertEqual([item["sku"] for item in cat_res.json()], ["SA-MILK-01"])

        # Update
        upd_res = self.client.put(
            f"/api/products/{prod_id}",
            json={
                "sku": "SA-MILK-01",
                "name": "Organic Whole Milk 1L",
                "barcode": "890111000101",
                "category": "Dairy",
                "supplier_id": supplier_id,
                "purchase_cost": 1.8,
                "selling_price": 3.99,
                "low_stock_threshold": 10,
            },
        )
        self.assertEqual(upd_res.status_code, 200, upd_res.text)
        self.assertEqual(upd_res.json()["name"], "Organic Whole Milk 1L")
        self.assertEqual(upd_res.json()["selling_price"], 3.99)

        # Delete
        del_res = self.client.delete(f"/api/products/{prod_id}")
        self.assertEqual(del_res.status_code, 200, del_res.text)
        self.assertEqual(self.client.get(f"/api/products/{prod_id}").status_code, 404)

    # 7. Foreign key relationships & cascading constraints
    def test_foreign_key_constraints_and_cascades(self) -> None:
        # Invalid supplier_id must fail cleanly
        bad_prod = self.client.post(
            "/api/products",
            json={
                "sku": "FK-BAD-01",
                "name": "Orphan Product",
                "barcode": "890999000001",
                "category": "Snacks",
                "supplier_id": 99999,
                "purchase_cost": 1.0,
                "selling_price": 2.0,
            },
        )
        self.assertEqual(bad_prod.status_code, 404)

        # Valid product + batch + low stock alert -> deleting product cascades batches & alerts
        prod = self.client.post(
            "/api/products",
            json={
                "sku": "FK-GOOD-01",
                "name": "Cascade Yogurt",
                "barcode": "890999000002",
                "category": "Dairy",
                "purchase_cost": 1.2,
                "selling_price": 2.8,
                "low_stock_threshold": 15,
            },
        ).json()
        batch_res = self.client.post(
            "/api/batches",
            json={
                "product_id": prod["id"],
                "batch_number": "YOG-B1",
                "quantity": 5,
                "manufacturing_date": (date.today() - timedelta(days=5)).isoformat(),
                "expiry_date": (date.today() + timedelta(days=2)).isoformat(),
                "purchase_cost": 1.2,
            },
        )
        self.assertEqual(batch_res.status_code, 201, batch_res.text)

        alerts_res = self.client.get("/api/alerts", params={"product_id": prod["id"]})
        self.assertEqual(alerts_res.status_code, 200)
        self.assertGreaterEqual(len(alerts_res.json()), 1)

        # Direct SQLAlchemy ORM FK check: Batch.product relationship resolves
        with sqlalchemy_session() as db:
            b = db.scalar(select(Batch).where(Batch.product_id == prod["id"]))
            self.assertIsNotNone(b)
            self.assertEqual(b.product.sku, "FK-GOOD-01")

        # Deleting product cascades Batches and Alerts
        self.assertEqual(self.client.delete(f"/api/products/{prod['id']}").status_code, 200)
        with sqlalchemy_session() as db:
            self.assertIsNone(db.scalar(select(Batch).where(Batch.product_id == prod["id"])))
            self.assertIsNone(db.scalar(select(Alert).where(Alert.product_id == prod["id"])))

        # Record with Sale_Items blocks product delete with 409 Conflict (FK ON DELETE RESTRICT)
        sold_prod = self.client.post(
            "/api/products",
            json={
                "sku": "FK-SOLD-01",
                "name": "Bestseller Juice",
                "barcode": "890999000003",
                "category": "Beverages",
                "purchase_cost": 1.0,
                "selling_price": 3.0,
                "low_stock_threshold": 5,
            },
        ).json()
        batch_sold = self.client.post(
            "/api/batches",
            json={
                "product_id": sold_prod["id"],
                "batch_number": "JUI-B1",
                "quantity": 20,
                "manufacturing_date": (date.today() - timedelta(days=5)).isoformat(),
                "expiry_date": (date.today() + timedelta(days=15)).isoformat(),
                "purchase_cost": 1.0,
            },
        )
        self.assertEqual(batch_sold.status_code, 201, batch_sold.text)
        sale_res = self.client.post(
            "/api/sales",
            json={
                "invoice_number": "INV-FK-001",
                "items": [{"product_id": sold_prod["id"], "quantity": 2, "unit_price": 3.0}],
            },
        )
        self.assertEqual(sale_res.status_code, 201, sale_res.text)
        conflict_del = self.client.delete(f"/api/products/{sold_prod['id']}")
        self.assertEqual(conflict_del.status_code, 409)

    # 8. Data persistence across backend restart
    def test_data_persistence_across_app_restart(self) -> None:
        created = self.client.post(
            "/api/products",
            json={
                "sku": "PERSIST-01",
                "name": "Cheddar Block",
                "barcode": "890777000001",
                "category": "Dairy",
                "purchase_cost": 3.0,
                "selling_price": 6.5,
                "low_stock_threshold": 8,
            },
        )
        self.assertEqual(created.status_code, 201)
        prod_id = created.json()["id"]

        persist_batch = self.client.post(
            "/api/batches",
            json={
                "product_id": prod_id,
                "batch_number": "CHED-01",
                "quantity": 12,
                "manufacturing_date": (date.today() - timedelta(days=5)).isoformat(),
                "expiry_date": (date.today() + timedelta(days=10)).isoformat(),
                "purchase_cost": 3.0,
            },
        )
        self.assertEqual(persist_batch.status_code, 201, persist_batch.text)

        # Simulate complete server shutdown + engine disposal + fresh FastAPI startup
        self.client.__exit__(None, None, None)
        reset_sqlalchemy_engine()
        self.app = create_app()
        self.client = TestClient(self.app)
        self.client.__enter__()

        fetched = self.client.get(f"/api/products/{prod_id}")
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["name"], "Cheddar Block")
        self.assertEqual(fetched.json()["total_stock"], 12)

        inv = self.client.get("/api/stock/inventory")
        self.assertEqual(inv.status_code, 200)
        inv_rows = inv.json()
        self.assertEqual(len(inv_rows), 1)
        self.assertEqual(inv_rows[0]["product_id"], prod_id)
        self.assertEqual(inv_rows[0]["total_stock"], 12)

    # 9. Safe SQLite backup & auth-protected database download
    def test_database_backup_and_protected_download_endpoint(self) -> None:
        self.client.post(
            "/api/products",
            json={
                "sku": "BAK-01",
                "name": "Backup Test Butter",
                "barcode": "890888000001",
                "category": "Dairy",
                "purchase_cost": 2.0,
                "selling_price": 4.5,
            },
        )

        # Direct safe online backup method
        backup_target = self.tmp_dir / "manual_backup.db"
        meta = create_database_backup(backup_target)
        self.assertTrue(backup_target.exists())
        self.assertGreater(meta["size_bytes"], 0)
        conn = sqlite3.connect(str(backup_target))
        try:
            count = conn.execute("SELECT COUNT(*) FROM Products;").fetchone()[0]
            self.assertEqual(count, 1)
        finally:
            conn.close()

        # Endpoint auth checks: anonymous -> 401, staff -> 403, owner -> 200/201
        staff_token = self.client.post(
            "/api/auth/register",
            json={
                "name": "Staff Backup",
                "email": "staffbak@smartshelf.test",
                "password": "StaffPassword1",
                "role": "staff",
            },
        ).json()["access_token"]
        owner_token = self.client.post(
            "/api/auth/register",
            json={
                "name": "Owner Backup",
                "email": "ownerbak@smartshelf.test",
                "password": "OwnerPassword1",
                "role": "owner",
            },
        ).json()["access_token"]
        # Clear any login cookies set by registration so anonymous requests truly have no auth
        self.client.post("/api/auth/logout")

        self.assertEqual(self.client.post("/api/db/backup").status_code, 401)
        self.assertEqual(self.client.get("/api/db/download").status_code, 401)

        self.assertEqual(
            self.client.post(
                "/api/db/backup",
                headers={"Authorization": f"Bearer {staff_token}"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                "/api/db/download",
                headers={"Authorization": f"Bearer {staff_token}"},
            ).status_code,
            403,
        )

        bak_res = self.client.post(
            "/api/db/backup",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        self.assertEqual(bak_res.status_code, 201, bak_res.text)
        self.assertIn("backup_filename", bak_res.json())

        dl_res = self.client.get(
            "/api/db/download",
            headers={"Authorization": f"Bearer {owner_token}"},
        )
        self.assertEqual(dl_res.status_code, 200)
        self.assertTrue(dl_res.content.startswith(b"SQLite format 3\x00"))


if __name__ == "__main__":
    unittest.main()
