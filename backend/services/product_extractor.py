"""Standardizes raw extracted rows into SmartShelf's Product/Batch schema without inventing values."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y-%m-%d %H:%M:%S",
)


def parse_clean_number(raw: Any) -> float | None:
    """Extracts numeric value from formatted currency/unit strings like '₹1,250.50' or '24 pcs'."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip()
    if not s:
        return None
    cleaned = re.sub(r"(?i)(rs\.?|inr|usd|eur|[$₹€,])", "", s).strip()
    match = re.match(r"^(-?\d+(?:\.\d+)?)\s*(?:[a-zA-Z%/]+.*)?$", cleaned)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def parse_quantity_and_unit(raw_qty: Any, raw_unit: Any) -> tuple[float | None, str]:
    """Parses numeric quantity and optional inline unit suffix (e.g. '15 kg')."""
    qty_num = parse_clean_number(raw_qty)
    unit = str(raw_unit or "").strip()
    if not unit and isinstance(raw_qty, str):
        m = re.match(r"^\s*-?\d+(?:\.\d+)?\s+([a-zA-Z]+)\s*$", raw_qty.strip())
        if m:
            unit = m.group(1)
    return qty_num, unit


def parse_iso_date(raw: Any) -> tuple[str | None, bool]:
    """
    Normalizes valid date representations to YYYY-MM-DD.
    Returns (iso_str, is_valid_format). Empty input yields (None, True).
    """
    if raw is None:
        return None, True
    s = str(raw).strip()
    if not s:
        return None, True
    # Strip ISO timestamp suffix cleanly
    if "T" in s and re.match(r"^\d{4}-\d{2}-\d{2}T", s):
        s = s.split("T", 1)[0]
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d"), True
        except ValueError:
            continue
    return s, False


def standardize_extracted_rows(
    *,
    raw_rows: list[dict[str, Any]],
    mappings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Applies field mappings to raw extracted rows, preserving original values and per-field
    confidence scores without fabricating missing mandatory values.
    """
    col_to_mapping = {m["source_column"]: m for m in mappings if m.get("target_field") != "ignore"}
    standardized_rows: list[dict[str, Any]] = []

    for idx, orig_row in enumerate(raw_rows):
        mapped: dict[str, Any] = {}
        confidences: dict[str, float] = {}

        for src_col, m in col_to_mapping.items():
            target = m["target_field"]
            raw_val = orig_row.get(src_col)
            if raw_val is None or str(raw_val).strip() == "":
                continue
            val_str = str(raw_val).strip()
            # Keep first non-empty mapped value if multiple columns hit same target
            if target not in mapped or str(mapped[target]).strip() == "":
                mapped[target] = val_str
                confidences[target] = float(m.get("confidence_score", 0.0))

        # Parse typed attributes without inventing missing mandatory values
        qty_num, inferred_unit = parse_quantity_and_unit(
            mapped.get("quantity"), mapped.get("unit")
        )
        if "quantity" in mapped:
            mapped["quantity"] = qty_num if qty_num is not None else mapped["quantity"]
        if inferred_unit and not mapped.get("unit"):
            mapped["unit"] = inferred_unit

        for price_key in ("purchase_cost", "selling_price"):
            if price_key in mapped:
                num = parse_clean_number(mapped[price_key])
                mapped[price_key] = num if num is not None else mapped[price_key]

        if "low_stock_threshold" in mapped:
            thr_num = parse_clean_number(mapped["low_stock_threshold"])
            if thr_num is not None and thr_num >= 0:
                mapped["low_stock_threshold"] = int(round(thr_num))

        if "expiry_date" in mapped:
            norm_exp, exp_ok = parse_iso_date(mapped["expiry_date"])
            if exp_ok and norm_exp:
                mapped["expiry_date"] = norm_exp
            else:
                mapped["_invalid_expiry_date"] = mapped["expiry_date"]

        if "manufacturing_date" in mapped:
            norm_mfg, mfg_ok = parse_iso_date(mapped["manufacturing_date"])
            if mfg_ok and norm_mfg:
                mapped["manufacturing_date"] = norm_mfg
            else:
                mapped["_invalid_manufacturing_date"] = mapped["manufacturing_date"]

        standardized_rows.append(
            {
                "row_index": idx,
                "original_row": dict(orig_row),
                "mapped_fields": mapped,
                "field_confidences": confidences,
            }
        )

    return standardized_rows
