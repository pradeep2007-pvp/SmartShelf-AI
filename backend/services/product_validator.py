"""Per-row Product Validation & Duplicate Detection against Turso/SQLite Products."""

from __future__ import annotations

from datetime import date
from typing import Any

from services.product_extractor import parse_clean_number, parse_iso_date


def _load_existing_product_indexes(conn: Any) -> dict[str, set[str]]:
    rows = conn.execute("SELECT sku, barcode, name FROM Products;").fetchall()
    return {
        "skus": {str(r["sku"]).strip().lower() for r in rows if r["sku"]},
        "barcodes": {str(r["barcode"]).strip().lower() for r in rows if r["barcode"]},
        "names": {str(r["name"]).strip().lower() for r in rows if r["name"]},
    }


def validate_import_rows(
    conn: Any,
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Validates standardized rows against SmartShelf's product/batch business rules,
    surfacing explicit per-row errors and intra-file + DB duplicates without silent drops.
    """
    existing = _load_existing_product_indexes(conn)
    seen_skus: set[str] = set()
    seen_barcodes: set[str] = set()
    seen_names: set[str] = set()
    today_iso = date.today().isoformat()

    validated: list[dict[str, Any]] = []
    for row in rows:
        if row.get("row_status") == "removed":
            validated.append(row)
            continue

        fields = dict(row.get("mapped_fields") or {})
        errors: list[str] = []
        dup_reasons: list[str] = []

        # 1. Mandatory Product Name
        name = str(fields.get("name") or "").strip()
        if len(name) < 2:
            errors.append("Missing or invalid Product Name (min 2 characters).")

        # 2. Category (mandatory in Products table)
        category = str(fields.get("category") or "").strip()
        if not category:
            errors.append("Missing Category.")

        # 3. Purchase Cost & Selling Price
        purchase_raw = fields.get("purchase_cost")
        purchase_cost = parse_clean_number(purchase_raw)
        if purchase_raw is None or str(purchase_raw).strip() == "":
            errors.append("Missing Purchase Price / Cost.")
        elif purchase_cost is None or purchase_cost <= 0:
            errors.append(f"Invalid Purchase Price '{purchase_raw}' (must be > 0).")
        else:
            fields["purchase_cost"] = round(purchase_cost, 2)

        selling_raw = fields.get("selling_price")
        selling_price = parse_clean_number(selling_raw)
        if selling_raw is None or str(selling_raw).strip() == "":
            errors.append("Missing Selling Price / MRP.")
        elif selling_price is None or selling_price <= 0:
            errors.append(f"Invalid Selling Price '{selling_raw}' (must be > 0).")
        else:
            fields["selling_price"] = round(selling_price, 2)

        # 4. Quantity
        qty_raw = fields.get("quantity")
        qty_val: float | None = None
        if qty_raw is not None and str(qty_raw).strip() != "":
            qty_val = parse_clean_number(qty_raw)
            if qty_val is None:
                errors.append(f"Invalid Quantity '{qty_raw}' (expected number).")
            elif qty_val < 0:
                errors.append(f"Negative Quantity ({qty_val}) is not allowed.")
            else:
                fields["quantity"] = int(round(qty_val))
        else:
            errors.append("Missing Quantity.")

        # 5. Dates & Expired check
        exp_raw = fields.get("_invalid_expiry_date") or fields.get("expiry_date")
        exp_iso, exp_valid = parse_iso_date(exp_raw)
        if not exp_valid:
            errors.append(f"Invalid Expiry Date format '{exp_raw}'. Expected YYYY-MM-DD or DD/MM/YYYY.")
        elif exp_iso:
            fields["expiry_date"] = exp_iso
            fields.pop("_invalid_expiry_date", None)
            if exp_iso <= today_iso:
                errors.append(f"Product batch is already expired or expires today ({exp_iso}).")

        mfg_raw = fields.get("_invalid_manufacturing_date") or fields.get("manufacturing_date")
        mfg_iso, mfg_valid = parse_iso_date(mfg_raw)
        if not mfg_valid:
            errors.append(f"Invalid Manufacturing Date format '{mfg_raw}'.")
        elif mfg_iso:
            fields["manufacturing_date"] = mfg_iso
            fields.pop("_invalid_manufacturing_date", None)
            if exp_valid and exp_iso and mfg_iso >= exp_iso:
                errors.append(f"Expiry Date ({exp_iso}) must be after Manufacturing Date ({mfg_iso}).")

        # 6. Duplicate identifiers (SKU, Barcode, or Product Name)
        sku = str(fields.get("sku") or "").strip()
        barcode = str(fields.get("barcode") or "").strip()
        if sku:
            sku_l = sku.lower()
            if sku_l in existing["skus"]:
                dup_reasons.append(f"SKU '{sku}' already exists in Products table")
            elif sku_l in seen_skus:
                dup_reasons.append(f"Duplicate SKU '{sku}' in document")
            seen_skus.add(sku_l)

        if barcode:
            bc_l = barcode.lower()
            if bc_l in existing["barcodes"]:
                dup_reasons.append(f"Barcode '{barcode}' already exists in Products table")
            elif bc_l in seen_barcodes:
                dup_reasons.append(f"Duplicate Barcode '{barcode}' in document")
            seen_barcodes.add(bc_l)

        if name:
            name_l = name.lower()
            if name_l in existing["names"] and not sku and not barcode:
                dup_reasons.append(f"Product '{name}' already exists in Products table")
            elif name_l in seen_names and not sku and not barcode:
                dup_reasons.append(f"Duplicate Product Name '{name}' in document")
            seen_names.add(name_l)

        is_dup = bool(dup_reasons)
        if is_dup:
            errors.extend(dup_reasons)

        row_copy = dict(row)
        row_copy["mapped_fields"] = fields
        row_copy["validation_errors"] = errors
        row_copy["is_duplicate"] = is_dup
        row_copy["duplicate_reason"] = "; ".join(dup_reasons)
        row_copy["row_status"] = "invalid" if errors else "valid"
        validated.append(row_copy)

    return validated
