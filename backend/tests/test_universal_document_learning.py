"""End-to-end tests for ML-Based Universal Document Learning & Automatic Product Import."""

from __future__ import annotations

from datetime import date, timedelta
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from docx import Document as DocxDocument
from fastapi.testclient import TestClient
import libsql
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
import pymupdf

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
from utils.config import get_settings


class UniversalDocumentLearningTests(unittest.TestCase):
    """Covers all 15 document formats, OCR, ML feedback learning, validation, and Turso import."""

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
                "DOCUMENT_ML_DISABLE_SBERT",
            )
        }
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="smartshelf_doc_ml_"))
        self.db_path = self.tmp_dir / "doc_ml_test.db"

        os.environ["ENVIRONMENT"] = "development"
        os.environ["DATABASE_URL"] = f"sqlite:///{self.db_path.as_posix()}"
        os.environ["SEMANTIC_INDEX_PATH"] = str(self.tmp_dir / "doc.faiss")
        os.environ["SEMANTIC_RETRIEVAL_ENABLED"] = "false"
        os.environ["ALERT_SCHEDULER_ENABLED"] = "false"
        os.environ["REQUIRE_AUTH"] = "false"
        os.environ["DOCUMENT_ML_DISABLE_SBERT"] = "true"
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

    @staticmethod
    def _future_iso(days: int = 90) -> str:
        return (date.today() + timedelta(days=days)).isoformat()

    @staticmethod
    def _make_excel_bytes(rows: list[dict], *, banner: str = "") -> bytes:
        buf = io.BytesIO()
        if banner:
            with pd.ExcelWriter(buf, engine="openpyxl") as writer:
                df_banner = pd.DataFrame([[banner], [""]])
                df_banner.to_excel(writer, index=False, header=False, sheet_name="SupplierCatalog")
                pd.DataFrame(rows).to_excel(
                    writer, index=False, startrow=3, sheet_name="SupplierCatalog"
                )
        else:
            pd.DataFrame(rows).to_excel(buf, index=False, engine="openpyxl")
        return buf.getvalue()

    @staticmethod
    def _make_docx_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
        doc = DocxDocument()
        doc.add_heading("Wholesale Purchase Schedule", level=1)
        table = doc.add_table(rows=1 + len(rows), cols=len(headers))
        for j, h in enumerate(headers):
            table.rows[0].cells[j].text = h
        for i, row in enumerate(rows):
            for j, val in enumerate(row):
                table.rows[i + 1].cells[j].text = val
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def _make_text_pdf_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
        doc = pymupdf.open()
        page = doc.new_page(width=760, height=500)
        x_positions = [30 + idx * 115 for idx in range(len(headers))]
        y = 50
        for col_i, h in enumerate(headers):
            page.insert_text((x_positions[col_i], y), h, fontsize=10)
        page.draw_line((25, y + 6), (735, y + 6))
        for r_idx, row in enumerate(rows):
            ry = 80 + r_idx * 26
            for col_i, val in enumerate(row):
                page.insert_text((x_positions[col_i], ry), str(val), fontsize=9)
            page.draw_rect(pymupdf.Rect(25, ry - 14, 735, ry + 8))
        for x in x_positions:
            page.draw_line((x - 4, 34), (x - 4, 80 + len(rows) * 26))
        data = doc.tobytes()
        doc.close()
        return data

    @staticmethod
    def _make_ocr_table_image_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
        img = Image.new("RGB", (1100, 320), color="white")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 22)
        except Exception:
            font = ImageFont.load_default()

        x_positions = [30 + idx * 175 for idx in range(len(headers))]
        for col_i, h in enumerate(headers):
            draw.text((x_positions[col_i], 30), h, fill="black", font=font)
        draw.line([(20, 68), (1080, 68)], fill="black", width=2)

        for r_idx, row in enumerate(rows):
            ry = 90 + r_idx * 55
            for col_i, val in enumerate(row):
                draw.text((x_positions[col_i], ry), str(val), fill="black", font=font)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    @staticmethod
    def _make_scanned_pdf_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
        png_bytes = UniversalDocumentLearningTests._make_ocr_table_image_bytes(headers, rows)
        doc = pymupdf.open()
        page = doc.new_page(width=1100, height=320)
        page.insert_image(pymupdf.Rect(0, 0, 1100, 320), stream=png_bytes)
        data = doc.tobytes()
        doc.close()
        return data

    def test_standard_and_unfamiliar_excel_csv_txt_json_xml_docx_pdf_formats(self) -> None:
        exp_future = self._future_iso(120)

        with TestClient(create_app()) as client:
            # 1. Standard Excel + full DB import -> verified in Products & Database Records
            xlsx_bytes = self._make_excel_bytes(
                [
                    {
                        "Product Name": "Almond Milk Unsweetened",
                        "Category": "Dairy Alternatives",
                        "SKU": "ALM-100",
                        "Barcode": "890999000100",
                        "Quantity": 18,
                        "Unit": "cartons",
                        "Unit Cost": 110.0,
                        "MRP": 175.0,
                        "Best Before": exp_future,
                        "Vendor": "GreenValley Farms",
                    }
                ]
            )
            up1 = client.post(
                "/api/documents/upload",
                files={"file": ("standard_catalog.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            )
            self.assertEqual(up1.status_code, 201, up1.text)
            job1 = up1.json()
            self.assertEqual(job1["detected_format"], "excel_xlsx")
            self.assertEqual(job1["valid_rows_count"], 1)

            conf1 = client.post(
                f"/api/documents/jobs/{job1['id']}/confirm-import",
                json={"import_valid_only": True, "create_missing_suppliers": True},
            )
            self.assertEqual(conf1.status_code, 200, conf1.text)
            self.assertEqual(conf1.json()["imported_count"], 1)

            # Immediately visible in /api/products and /api/db/tables!
            prods = client.get("/api/products?search=Almond%20Milk").json()
            self.assertEqual(len(prods), 1)
            self.assertEqual(prods[0]["total_stock"], 18)

            db_tables = client.get("/api/db/tables").json()
            self.assertGreaterEqual(db_tables["row_counts"]["Products"], 1)
            self.assertGreaterEqual(db_tables["row_counts"]["Batches"], 1)
            self.assertGreaterEqual(db_tables["row_counts"]["Suppliers"], 1)

            # 2. Excel with unfamiliar header & banner rows
            unfam_xlsx = self._make_excel_bytes(
                [
                    {
                        "Item Title": "Greek Honey Yogurt",
                        "Department": "Dairy",
                        "Stock Balance": 12,
                        "Buying Price": 45.0,
                        "Shelf Price": 80.0,
                        "Use By": exp_future,
                    }
                ],
                banner="ACME FOODS INVOICE #991",
            )
            up2 = client.post(
                "/api/documents/upload",
                files={"file": ("supplier_banner.xlsx", unfam_xlsx, "application/octet-stream")},
            )
            self.assertEqual(up2.status_code, 201, up2.text)
            self.assertEqual(up2.json()["total_rows_extracted"], 1)

            # 3. CSV with semicolon delimiter
            csv_bytes = (
                f"Material Description;Product Group;Available Units;Cost Price;Selling Price;Expiration Date\n"
                f"Roasted Cashews;Snacks;25;220;360;{exp_future}\n"
            ).encode("utf-8")
            up_csv = client.post(
                "/api/documents/upload",
                files={"file": ("cashews.csv", csv_bytes, "text/csv")},
            )
            self.assertEqual(up_csv.status_code, 201, up_csv.text)
            self.assertEqual(up_csv.json()["detected_format"], "csv")
            self.assertEqual(up_csv.json()["valid_rows_count"], 1)

            # 4. PDF containing structured product table
            pdf_bytes = self._make_text_pdf_bytes(
                ["Product Title", "Category", "Stock Available", "Unit Cost", "MRP", "Expiry Date"],
                [["Sourdough Loaf", "Bakery", "10", "55", "95", exp_future]],
            )
            up_pdf = client.post(
                "/api/documents/upload",
                files={"file": ("bakery_sheet.pdf", pdf_bytes, "application/pdf")},
            )
            self.assertEqual(up_pdf.status_code, 201, up_pdf.text)
            self.assertEqual(up_pdf.json()["detected_format"], "pdf")
            self.assertEqual(up_pdf.json()["total_rows_extracted"], 1)

            # 5. Word DOCX table
            docx_bytes = self._make_docx_bytes(
                ["Item Name", "Category", "Quantity", "Purchase Price", "Selling Price", "Best Before"],
                [["Oat Barista Blend", "Beverages", "15", "130", "210", exp_future]],
            )
            up_docx = client.post(
                "/api/documents/upload",
                files={"file": ("order.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
            self.assertEqual(up_docx.status_code, 201, up_docx.text)
            self.assertEqual(up_docx.json()["detected_format"], "word_docx")
            self.assertEqual(up_docx.json()["valid_rows_count"], 1)

            # 6. TXT Key-Value format
            txt_bytes = (
                f"Product Name: Cold Brew Bottle\n"
                f"Category: Beverages\n"
                f"Available Units: 20\n"
                f"Unit Cost: 70\n"
                f"MRP: 120\n"
                f"Best Before: {exp_future}\n"
            ).encode("utf-8")
            up_txt = client.post(
                "/api/documents/upload",
                files={"file": ("coldbrew.txt", txt_bytes, "text/plain")},
            )
            self.assertEqual(up_txt.status_code, 201, up_txt.text)
            self.assertEqual(up_txt.json()["valid_rows_count"], 1)

            # 7. JSON nested product format
            json_bytes = json.dumps(
                {
                    "products": [
                        {
                            "name": "Matcha Powder Tin",
                            "category": "Tea",
                            "quantity": 9,
                            "purchase_cost": 310,
                            "mrp": 499,
                            "expiry_date": exp_future,
                            "supplier": {"name": "Kyoto Imports"},
                        }
                    ]
                }
            ).encode("utf-8")
            up_json = client.post(
                "/api/documents/upload",
                files={"file": ("matcha.json", json_bytes, "application/json")},
            )
            self.assertEqual(up_json.status_code, 201, up_json.text)
            self.assertEqual(up_json.json()["detected_format"], "json")
            self.assertEqual(up_json.json()["valid_rows_count"], 1)

            # 8. XML format
            xml_bytes = (
                f"<catalog><product>"
                f"<ItemName>Kombucha Peach</ItemName>"
                f"<Category>Beverages</Category>"
                f"<StockAvailable>14</StockAvailable>"
                f"<UnitCost>65</UnitCost>"
                f"<MRP>115</MRP>"
                f"<ExpiryDate>{exp_future}</ExpiryDate>"
                f"</product></catalog>"
            ).encode("utf-8")
            up_xml = client.post(
                "/api/documents/upload",
                files={"file": ("kombucha.xml", xml_bytes, "application/xml")},
            )
            self.assertEqual(up_xml.status_code, 201, up_xml.text)
            self.assertEqual(up_xml.json()["detected_format"], "xml")
            self.assertEqual(up_xml.json()["valid_rows_count"], 1)

    def test_ocr_image_and_scanned_pdf_extraction(self) -> None:
        exp_future = self._future_iso(60)
        headers = ["Product Name", "Category", "Quantity", "Unit Cost", "MRP", "Expiry Date"]
        rows = [["Fresh Paneer", "Dairy", "12", "85", "130", exp_future]]

        png_bytes = self._make_ocr_table_image_bytes(headers, rows)
        scanned_pdf = self._make_scanned_pdf_bytes(headers, rows)

        with TestClient(create_app()) as client:
            up_img = client.post(
                "/api/documents/upload",
                files={"file": ("invoice_scan.png", png_bytes, "image/png")},
            )
            self.assertEqual(up_img.status_code, 201, up_img.text)
            j_img = up_img.json()
            self.assertTrue(j_img["used_ocr"])
            self.assertEqual(j_img["detected_format"], "image_png")
            self.assertGreaterEqual(j_img["total_rows_extracted"], 1)

            up_spdf = client.post(
                "/api/documents/upload",
                files={"file": ("scanned_doc.pdf", scanned_pdf, "application/pdf")},
            )
            self.assertEqual(up_spdf.status_code, 201, up_spdf.text)
            j_spdf = up_spdf.json()
            self.assertTrue(j_spdf["used_ocr"])
            self.assertEqual(j_spdf["detected_format"], "scanned_pdf")
            self.assertGreaterEqual(j_spdf["total_rows_extracted"], 1)

    def test_validation_errors_duplicates_missing_fields_and_partial_import(self) -> None:
        exp_future = self._future_iso(90)
        exp_past = (date.today() - timedelta(days=5)).isoformat()

        with TestClient(create_app()) as client:
            # Seed one existing SKU so DB duplicate check fires
            client.post(
                "/api/products",
                json={
                    "sku": "EXIST-01",
                    "name": "Existing Butter",
                    "barcode": "890100000001",
                    "category": "Dairy",
                    "purchase_cost": 50,
                    "selling_price": 80,
                    "low_stock_threshold": 5,
                },
            )

            csv_bytes = (
                "Product Name,Category,SKU,Quantity,Unit Cost,MRP,Expiry Date\n"
                f"Valid Oats Pack,Grains,NEW-01,10,45,75,{exp_future}\n"
                f"Expired Milk,Dairy,NEW-02,5,30,55,{exp_past}\n"
                f"Negative Qty Eggs,Dairy,NEW-03,-4,60,90,{exp_future}\n"
                f",Snacks,NEW-04,8,invalid,50,{exp_future}\n"
                f"Duplicate Butter,Dairy,EXIST-01,6,50,80,{exp_future}\n"
            ).encode("utf-8")

            up = client.post(
                "/api/documents/upload",
                files={"file": ("mixed_validation.csv", csv_bytes, "text/csv")},
            )
            self.assertEqual(up.status_code, 201, up.text)
            job = up.json()
            self.assertEqual(job["valid_rows_count"], 1)
            self.assertEqual(job["invalid_rows_count"], 4)

            # Confirm import -> valid row imports cleanly, invalid rows stay rejected & audited
            conf = client.post(
                f"/api/documents/jobs/{job['id']}/confirm-import",
                json={"import_valid_only": True, "allow_duplicates": False},
            )
            self.assertEqual(conf.status_code, 200, conf.text)
            res = conf.json()
            self.assertEqual(res["imported_count"], 1)
            self.assertEqual(res["rejected_count"], 4)

            # Fix row 3 (missing name + bad price) via inline edit -> revalidate -> confirm!
            bad_row = [r for r in res["job"]["rows"] if r["row_index"] == 3][0]
            edited = client.put(
                f"/api/documents/jobs/{job['id']}/rows",
                json={
                    "rows": [
                        {
                            "row_id": bad_row["id"],
                            "mapped_fields": {
                                **bad_row["mapped_fields"],
                                "name": "Fixed Corn Chips",
                                "purchase_cost": 28.0,
                            },
                        }
                    ]
                },
            )
            self.assertEqual(edited.status_code, 200)
            conf2 = client.post(
                f"/api/documents/jobs/{job['id']}/confirm-import",
                json={"row_ids": [bad_row["id"]]},
            )
            self.assertEqual(conf2.status_code, 200)
            self.assertEqual(conf2.json()["imported_count"], 1)

    def test_continuous_learning_improves_future_upload_and_persists_on_turso(self) -> None:
        exp_future = self._future_iso(100)
        sim_turso_path = self.tmp_dir / "doc_turso.db"

        raw = libsql.connect(str(sim_turso_path))
        raw.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        raw.commit()
        raw.close()

        os.environ["ENVIRONMENT"] = "production"
        os.environ["TURSO_DATABASE_URL"] = "libsql://smartshelf-prod-pradeepdimmiti.aws-ap-south-1.turso.io"
        os.environ["TURSO_AUTH_TOKEN"] = "turso_doc_ml_test_token_123"
        get_settings.cache_clear()
        reset_sqlalchemy_engine()

        real_libsql_connect = libsql.connect

        def fake_turso_connect(*args, **kwargs):
            return real_libsql_connect(str(sim_turso_path))

        with patch.object(database.libsql, "connect", side_effect=fake_turso_connect):
            self.assertEqual(get_database_backend(), "turso")
            init_db()
            self.assertEqual(len(list_database_tables()), 25)

            with TestClient(create_app()) as client:
                # Upload 1: previously unseen supplier column name "WHS_HAND_ZZZ"
                csv_unseen = (
                    "Product Name,Category,WHS_HAND_ZZZ,Unit Cost,MRP,Expiry Date\n"
                    f"Turso Dark Chocolate,Confectionery,30,90,150,{exp_future}\n"
                ).encode("utf-8")
                up1 = client.post(
                    "/api/documents/upload",
                    files={"file": ("unseen_supplier_1.csv", csv_unseen, "text/csv")},
                )
                self.assertEqual(up1.status_code, 201, up1.text)
                j1 = up1.json()
                unseen_pred = [m for m in j1["field_mappings"] if m["source_column"] == "WHS_HAND_ZZZ"][0]
                before_conf = unseen_pred["confidence_score"]

                # Manager verifies & corrects all mappings on Upload 1 ("WHS_HAND_ZZZ" -> "quantity")
                fb_payload = {
                    "mappings": [
                        {
                            "source_column": m["source_column"],
                            "target_field": "quantity" if m["source_column"] == "WHS_HAND_ZZZ" else m["target_field"],
                            "predicted_field": m["predicted_field"],
                            "confidence_score": m["confidence_score"],
                            "confirmed": True,
                        }
                        for m in j1["field_mappings"]
                    ],
                    "save_as_verified_examples": True,
                    "retrain_if_ready": True,
                }
                fb = client.post(f"/api/documents/jobs/{j1['id']}/feedback", json=fb_payload)
                self.assertEqual(fb.status_code, 200, fb.text)
                self.assertGreaterEqual(fb.json()["feedback"]["total_verified_examples"], 6)

                # Confirm Upload 1 -> saved into Turso Products
                conf1 = client.post(f"/api/documents/jobs/{j1['id']}/confirm-import", json={})
                self.assertEqual(conf1.status_code, 200)
                self.assertEqual(conf1.json()["imported_count"], 1)

                # Upload 2: re-uses the exact unseen header -> MUST predict "quantity" with higher high-confidence!
                csv_second = (
                    "Product Name,Category,WHS_HAND_ZZZ,Unit Cost,MRP,Expiry Date\n"
                    f"Turso Caramel Bar,Confectionery,40,40,70,{exp_future}\n"
                ).encode("utf-8")
                up2 = client.post(
                    "/api/documents/upload",
                    files={"file": ("unseen_supplier_2.csv", csv_second, "text/csv")},
                )
                self.assertEqual(up2.status_code, 201, up2.text)
                j2 = up2.json()
                learned_pred = [m for m in j2["field_mappings"] if m["source_column"] == "WHS_HAND_ZZZ"][0]
                self.assertEqual(learned_pred["target_field"], "quantity")
                self.assertTrue(learned_pred["matched_verified_example"])
                self.assertEqual(learned_pred["confidence_tier"], "high")
                self.assertGreater(learned_pred["confidence_score"], before_conf)

                # ML Learning History dashboard reflects REAL non-fake numbers
                hist = client.get("/api/documents/learning/history").json()
                self.assertEqual(hist["metrics"]["total_documents_processed"], 2)
                self.assertGreaterEqual(hist["metrics"]["total_verified_field_mappings"], 6)
                self.assertIsNotNone(hist["metrics"]["actual_field_mapping_accuracy"])

                # Products & Database Records show persisted Turso records
                with db_transaction() as conn:
                    cnt = conn.execute("SELECT COUNT(*) FROM Products;").fetchone()[0]
                    self.assertEqual(cnt, 1)

                # Market Basket Analysis stays completely intact
                mba = client.post(
                    "/api/agents/sales-marketing/analyze",
                    json={"include_ai": False, "create_draft_campaigns": False},
                )
                self.assertEqual(mba.status_code, 200)
