"""Database-backed Recipe management and Expiry-Based Recipe Combo Optimization service.

Supports both remote Turso (libSQL) and local SQLite via ``database.db_transaction``.
Maintains strict separation from Market Basket Analysis (``sales_marketing_agent``):
combos are derived exclusively from explicit ``Recipes``, ``Recipe_Ingredients``,
``Recipe_Ingredient_Alternatives``, real non-expired ``Batches``, and deterministic
Python financial modeling.
"""

from __future__ import annotations

import itertools
import math
from datetime import datetime, timezone
from typing import Any

from fastapi import status

from agents.prompts import RECIPE_COMBO_SYSTEM_PROMPT, build_recipe_combo_prompt
from database import db_transaction
from schemas import (
    GroqRecipeComboExplanation,
    RecipeAlternativeCreate,
    RecipeAlternativeUpdate,
    RecipeComboOptimizeRequest,
    RecipeComboStatusUpdate,
    RecipeComboUpdate,
    RecipeCreate,
    RecipeIngredientAdd,
    RecipeUpdate,
)
from services.groq_service import groq_service
from utils.exceptions import AppException, ConflictException, NotFoundException
from utils.expiry_utils import calculate_remaining_days, classify_expiry_risk
from utils.logging_utils import get_error_logger

logger = get_error_logger()

DEFAULT_ALLOWED_WINDOWS = (1, 2, 3, 7)


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


# ==============================================================================
# Inventory & Sales Demand Helpers (SQLite / Turso Compatible)
# ==============================================================================


def _load_product_inventory_map(conn: Any, expiry_window_days: int) -> dict[int, dict[str, Any]]:
    """Loads every product along with FEFO non-expired batches and expiry-risk metrics."""
    product_rows = conn.execute(
        """
        SELECT id, sku, name, barcode, category, description, aisle,
               purchase_cost, selling_price, low_stock_threshold
        FROM Products
        ORDER BY id ASC;
        """
    ).fetchall()

    batch_rows = conn.execute(
        """
        SELECT id, product_id, batch_number, quantity, purchase_cost, manufacturing_date, expiry_date
        FROM Batches
        WHERE quantity > 0
        ORDER BY date(expiry_date) ASC, id ASC;
        """
    ).fetchall()

    sales_rows = conn.execute(
        """
        SELECT
            si.product_id,
            SUM(CASE WHEN date(s.sold_at) >= date('now', '-14 days') THEN si.quantity ELSE 0 END) AS qty_14d,
            SUM(CASE WHEN date(s.sold_at) < date('now', '-14 days') AND date(s.sold_at) >= date('now', '-28 days') THEN si.quantity ELSE 0 END) AS qty_prev_14d,
            COUNT(DISTINCT CASE WHEN date(s.sold_at) >= date('now', '-28 days') THEN date(s.sold_at) END) AS active_days_28d,
            COUNT(DISTINCT CASE WHEN date(s.sold_at) >= date('now', '-14 days') THEN s.id END) AS tx_count_14d
        FROM Sale_Items si
        JOIN Sales s ON s.id = si.sale_id
        GROUP BY si.product_id;
        """
    ).fetchall()

    sales_by_product: dict[int, dict[str, Any]] = {}
    for row in sales_rows:
        pid = int(row["product_id"])
        qty_14d = _safe_float(row["qty_14d"])
        qty_prev = _safe_float(row["qty_prev_14d"])
        active_days = int(row["active_days_28d"] or 0)
        tx_count = int(row["tx_count_14d"] or 0)

        avg_14 = qty_14d / 14.0
        avg_prev = qty_prev / 14.0
        # Mildly weight recent momentum while staying conservative
        forecast_daily = round(max(0.0, (0.65 * avg_14 + 0.35 * avg_prev) if qty_prev > 0 else avg_14), 4)

        if active_days >= 5 and tx_count >= 5:
            confidence = "high"
        elif active_days >= 2 and (qty_14d + qty_prev) > 0:
            confidence = "medium"
        else:
            confidence = "low"

        sales_by_product[pid] = {
            "qty_14d": round(qty_14d, 2),
            "qty_prev_14d": round(qty_prev, 2),
            "active_days_28d": active_days,
            "forecast_daily_sales": forecast_daily,
            "confidence_level": confidence,
        }

    batches_by_product: dict[int, list[dict[str, Any]]] = {}
    for brow in batch_rows:
        pid = int(brow["product_id"])
        remaining_days = calculate_remaining_days(brow["expiry_date"])
        risk = classify_expiry_risk(remaining_days)
        sell_allowed = remaining_days >= 0
        batches_by_product.setdefault(pid, []).append(
            {
                "id": int(brow["id"]),
                "product_id": pid,
                "batch_number": brow["batch_number"],
                "quantity": _safe_float(brow["quantity"]),
                "purchase_cost": _safe_float(brow["purchase_cost"]),
                "expiry_date": brow["expiry_date"],
                "remaining_days": remaining_days,
                "expiry_risk": risk,
                "sell_allowed": sell_allowed,
            }
        )

    inventory_map: dict[int, dict[str, Any]] = {}
    for prow in product_rows:
        pid = int(prow["id"])
        all_batches = batches_by_product.get(pid, [])
        # Strict rule: never include expired batches (remaining_days < 0)
        sellable_batches = [b for b in all_batches if b["sell_allowed"] and b["quantity"] > 0]
        sellable_batches.sort(key=lambda item: (item["remaining_days"], item["id"]))
        expired_qty = round(sum(b["quantity"] for b in all_batches if not b["sell_allowed"]), 2)
        sellable_qty = round(sum(b["quantity"] for b in sellable_batches), 2)

        at_risk_batches = [b for b in sellable_batches if b["remaining_days"] <= expiry_window_days]
        at_risk_qty = round(sum(b["quantity"] for b in at_risk_batches), 2)

        nearest_batch = sellable_batches[0] if sellable_batches else None
        nearest_days = int(nearest_batch["remaining_days"]) if nearest_batch else None

        sales_stats = sales_by_product.get(
            pid,
            {
                "qty_14d": 0.0,
                "qty_prev_14d": 0.0,
                "active_days_28d": 0,
                "forecast_daily_sales": 0.0,
                "confidence_level": "low",
            },
        )
        daily_demand = sales_stats["forecast_daily_sales"]
        at_risk_horizon = (
            max(1, min(b["remaining_days"] for b in at_risk_batches) + 1)
            if at_risk_batches
            else 0
        )
        expected_sales_before_expiry = (
            round(min(at_risk_qty, daily_demand * at_risk_horizon), 2) if at_risk_batches else 0.0
        )
        estimated_unsold_at_risk = (
            round(max(0.0, at_risk_qty - expected_sales_before_expiry), 2) if at_risk_batches else 0.0
        )
        unit_cost = _safe_float(
            nearest_batch["purchase_cost"] if nearest_batch else prow["purchase_cost"],
            _safe_float(prow["purchase_cost"]),
        )
        potential_loss = round(estimated_unsold_at_risk * unit_cost, 2)

        inventory_map[pid] = {
            "product_id": pid,
            "sku": prow["sku"],
            "name": prow["name"],
            "category": prow["category"],
            "unit": "units",
            "cost_price": _safe_float(prow["purchase_cost"]),
            "selling_price": _safe_float(prow["selling_price"]),
            "low_stock_threshold": int(prow["low_stock_threshold"] or 0),
            "sellable_stock": sellable_qty,
            "expired_stock": expired_qty,
            "sellable_batches": sellable_batches,
            "at_risk_batches": at_risk_batches,
            "at_risk_quantity": at_risk_qty,
            "nearest_batch": nearest_batch,
            "nearest_remaining_days": nearest_days,
            "is_at_risk": at_risk_qty > 0,
            "forecast_daily_sales": daily_demand,
            "expected_sales_before_expiry": expected_sales_before_expiry,
            "estimated_unsold_quantity": estimated_unsold_at_risk,
            "potential_expiry_loss": potential_loss,
            "confidence_level": sales_stats["confidence_level"],
            "active_days_28d": sales_stats["active_days_28d"],
        }

    return inventory_map


def _validate_products_exist(conn: Any, product_ids: list[int]) -> None:
    if not product_ids:
        return
    unique_ids = sorted(set(product_ids))
    placeholders = ",".join("?" for _ in unique_ids)
    rows = conn.execute(
        f"SELECT id FROM Products WHERE id IN ({placeholders});",
        tuple(unique_ids),
    ).fetchall()
    found = {int(r["id"]) for r in rows}
    missing = [pid for pid in unique_ids if pid not in found]
    if missing:
        raise NotFoundException(f"Product ID(s) not found: {missing}")


# ==============================================================================
# Recipe CRUD Operations
# ==============================================================================


def _serialize_recipe(
    conn: Any,
    recipe_row: Any,
    inventory_map: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    rid = int(recipe_row["id"])
    ing_rows = conn.execute(
        """
        SELECT ri.id, ri.recipe_id, ri.product_id, ri.required_quantity, ri.unit, ri.is_optional
        FROM Recipe_Ingredients ri
        WHERE ri.recipe_id = ?
        ORDER BY ri.id ASC;
        """,
        (rid,),
    ).fetchall()

    alt_rows = conn.execute(
        """
        SELECT ria.id, ria.recipe_ingredient_id, ria.alternative_product_id, ria.approved
        FROM Recipe_Ingredient_Alternatives ria
        JOIN Recipe_Ingredients ri ON ri.id = ria.recipe_ingredient_id
        WHERE ri.recipe_id = ?
        ORDER BY ria.id ASC;
        """,
        (rid,),
    ).fetchall()

    alts_by_ing: dict[int, list[dict[str, Any]]] = {}
    for arow in alt_rows:
        alt_pid = int(arow["alternative_product_id"])
        pinfo = inventory_map.get(alt_pid)
        alts_by_ing.setdefault(int(arow["recipe_ingredient_id"]), []).append(
            {
                "id": int(arow["id"]),
                "recipe_ingredient_id": int(arow["recipe_ingredient_id"]),
                "alternative_product_id": alt_pid,
                "product_name": pinfo["name"] if pinfo else f"Product #{alt_pid}",
                "sku": pinfo["sku"] if pinfo else None,
                "selling_price": pinfo["selling_price"] if pinfo else 0.0,
                "cost_price": pinfo["cost_price"] if pinfo else 0.0,
                "sellable_stock": pinfo["sellable_stock"] if pinfo else 0.0,
                "nearest_remaining_days": pinfo["nearest_remaining_days"] if pinfo else None,
                "approved": bool(arow["approved"]),
            }
        )

    ingredients: list[dict[str, Any]] = []
    for irow in ing_rows:
        ing_id = int(irow["id"])
        pid = int(irow["product_id"])
        pinfo = inventory_map.get(pid)
        req_qty = _safe_float(irow["required_quantity"])
        sellable = pinfo["sellable_stock"] if pinfo else 0.0
        alts = alts_by_ing.get(ing_id, [])
        has_approved_alt_stock = any(
            alt["approved"] and alt["sellable_stock"] >= req_qty for alt in alts
        )
        ingredients.append(
            {
                "id": ing_id,
                "recipe_id": rid,
                "product_id": pid,
                "product_name": pinfo["name"] if pinfo else f"Product #{pid}",
                "sku": pinfo["sku"] if pinfo else None,
                "required_quantity": req_qty,
                "unit": irow["unit"],
                "is_optional": bool(irow["is_optional"]),
                "selling_price": pinfo["selling_price"] if pinfo else 0.0,
                "cost_price": pinfo["cost_price"] if pinfo else 0.0,
                "sellable_stock": sellable,
                "expired_stock": pinfo["expired_stock"] if pinfo else 0.0,
                "at_risk_quantity": pinfo["at_risk_quantity"] if pinfo else 0.0,
                "nearest_remaining_days": pinfo["nearest_remaining_days"] if pinfo else None,
                "is_available": sellable >= req_qty or has_approved_alt_stock,
                "alternatives": alts,
            }
        )

    all_required_available = bool(ingredients) and all(
        ing["is_optional"] or ing["is_available"] for ing in ingredients
    )
    return {
        "id": rid,
        "name": recipe_row["name"],
        "description": recipe_row["description"],
        "preparation_instructions": recipe_row["preparation_instructions"],
        "created_at": recipe_row["created_at"],
        "updated_at": recipe_row["updated_at"],
        "ingredient_count": len(ingredients),
        "all_required_available": all_required_available,
        "ingredients": ingredients,
    }


def list_recipes(expiry_window_days: int = 3) -> list[dict[str, Any]]:
    """Lists all database-backed recipes with current batch-backed availability."""
    with db_transaction() as conn:
        inventory_map = _load_product_inventory_map(conn, expiry_window_days)
        rows = conn.execute("SELECT * FROM Recipes ORDER BY id DESC;").fetchall()
        return [_serialize_recipe(conn, row, inventory_map) for row in rows]


def get_recipe_by_id(recipe_id: int, expiry_window_days: int = 3) -> dict[str, Any]:
    """Returns full recipe detail, ingredients, stock status, and alternatives."""
    with db_transaction() as conn:
        row = conn.execute("SELECT * FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        if not row:
            raise NotFoundException(f"Recipe {recipe_id} not found.")
        inventory_map = _load_product_inventory_map(conn, expiry_window_days)
        return _serialize_recipe(conn, row, inventory_map)


def _insert_ingredient_row(
    conn: Any,
    recipe_id: int,
    product_id: int,
    required_quantity: float,
    unit: str,
    is_optional: bool,
    alternatives: list[Any],
) -> int:
    existing = conn.execute(
        "SELECT id FROM Recipe_Ingredients WHERE recipe_id = ? AND product_id = ?;",
        (recipe_id, product_id),
    ).fetchone()
    if existing:
        raise ConflictException(
            f"Product {product_id} is already an ingredient in recipe {recipe_id}."
        )
    cursor = conn.execute(
        """
        INSERT INTO Recipe_Ingredients (recipe_id, product_id, required_quantity, unit, is_optional)
        VALUES (?, ?, ?, ?, ?);
        """,
        (recipe_id, product_id, float(required_quantity), unit.strip(), 1 if is_optional else 0),
    )
    ing_id = int(cursor.lastrowid)
    seen_alts: set[int] = {product_id}
    for alt in alternatives:
        alt_pid = int(alt.alternative_product_id)
        if alt_pid in seen_alts:
            continue
        seen_alts.add(alt_pid)
        conn.execute(
            """
            INSERT INTO Recipe_Ingredient_Alternatives (recipe_ingredient_id, alternative_product_id, approved)
            VALUES (?, ?, ?);
            """,
            (ing_id, alt_pid, 1 if alt.approved else 0),
        )
    return ing_id


def create_recipe(payload: RecipeCreate) -> dict[str, Any]:
    """Creates a recipe and optional ingredients/alternatives in one transaction."""
    product_ids: list[int] = []
    for ing in payload.ingredients:
        product_ids.append(ing.product_id)
        for alt in ing.alternatives:
            product_ids.append(alt.alternative_product_id)

    with db_transaction() as conn:
        _validate_products_exist(conn, product_ids)
        dup = conn.execute(
            "SELECT id FROM Recipes WHERE LOWER(name) = LOWER(?);",
            (payload.name.strip(),),
        ).fetchone()
        if dup:
            raise ConflictException(f"Recipe named '{payload.name.strip()}' already exists.")

        now = _utc_now_str()
        cursor = conn.execute(
            """
            INSERT INTO Recipes (name, description, preparation_instructions, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            (
                payload.name.strip(),
                (payload.description or "").strip(),
                (payload.preparation_instructions or "").strip(),
                now,
                now,
            ),
        )
        recipe_id = int(cursor.lastrowid)
        for ing in payload.ingredients:
            _insert_ingredient_row(
                conn,
                recipe_id,
                ing.product_id,
                ing.required_quantity,
                ing.unit,
                ing.is_optional,
                ing.alternatives,
            )

        row = conn.execute("SELECT * FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        return _serialize_recipe(conn, row, inventory_map)


def update_recipe(recipe_id: int, payload: RecipeUpdate) -> dict[str, Any]:
    """Updates recipe metadata."""
    with db_transaction() as conn:
        row = conn.execute("SELECT * FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        if not row:
            raise NotFoundException(f"Recipe {recipe_id} not found.")

        new_name = payload.name.strip() if payload.name is not None else row["name"]
        if payload.name is not None:
            dup = conn.execute(
                "SELECT id FROM Recipes WHERE LOWER(name) = LOWER(?) AND id != ?;",
                (new_name, recipe_id),
            ).fetchone()
            if dup:
                raise ConflictException(f"Recipe named '{new_name}' already exists.")

        new_desc = (
            payload.description.strip()
            if payload.description is not None
            else row["description"]
        )
        new_instr = (
            payload.preparation_instructions.strip()
            if payload.preparation_instructions is not None
            else row["preparation_instructions"]
        )
        conn.execute(
            """
            UPDATE Recipes
            SET name = ?, description = ?, preparation_instructions = ?, updated_at = ?
            WHERE id = ?;
            """,
            (new_name, new_desc, new_instr, _utc_now_str(), recipe_id),
        )
        updated = conn.execute("SELECT * FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        return _serialize_recipe(conn, updated, inventory_map)


def delete_recipe(recipe_id: int) -> dict[str, Any]:
    """Deletes a recipe and explicitly cleans child ingredient/alternative/combo rows."""
    with db_transaction() as conn:
        row = conn.execute("SELECT id, name FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        if not row:
            raise NotFoundException(f"Recipe {recipe_id} not found.")

        # Explicit child cleanup ensures consistent behavior across SQLite & remote Turso
        conn.execute(
            """
            DELETE FROM Recipe_Ingredient_Alternatives
            WHERE recipe_ingredient_id IN (
                SELECT id FROM Recipe_Ingredients WHERE recipe_id = ?
            );
            """,
            (recipe_id,),
        )
        conn.execute("DELETE FROM Recipe_Ingredients WHERE recipe_id = ?;", (recipe_id,))
        conn.execute(
            """
            DELETE FROM Recipe_Combo_Items
            WHERE combo_id IN (SELECT id FROM Recipe_Combos WHERE recipe_id = ?);
            """,
            (recipe_id,),
        )
        conn.execute("DELETE FROM Recipe_Combos WHERE recipe_id = ?;", (recipe_id,))
        conn.execute("DELETE FROM Recipes WHERE id = ?;", (recipe_id,))
        return {"deleted": True, "recipe_id": recipe_id, "name": row["name"]}


def add_ingredient(recipe_id: int, payload: RecipeIngredientAdd) -> dict[str, Any]:
    """Adds an ingredient (and optional approved alternatives) to an existing recipe."""
    product_ids = [payload.product_id] + [
        alt.alternative_product_id for alt in payload.alternatives
    ]
    with db_transaction() as conn:
        row = conn.execute("SELECT id FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        if not row:
            raise NotFoundException(f"Recipe {recipe_id} not found.")
        _validate_products_exist(conn, product_ids)
        _insert_ingredient_row(
            conn,
            recipe_id,
            payload.product_id,
            payload.required_quantity,
            payload.unit,
            payload.is_optional,
            payload.alternatives,
        )
        conn.execute("UPDATE Recipes SET updated_at = ? WHERE id = ?;", (_utc_now_str(), recipe_id))
        updated = conn.execute("SELECT * FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        return _serialize_recipe(conn, updated, inventory_map)


def remove_ingredient(recipe_id: int, ingredient_id: int) -> dict[str, Any]:
    """Removes an ingredient and its alternatives from a recipe."""
    with db_transaction() as conn:
        ing = conn.execute(
            "SELECT id FROM Recipe_Ingredients WHERE id = ? AND recipe_id = ?;",
            (ingredient_id, recipe_id),
        ).fetchone()
        if not ing:
            raise NotFoundException(
                f"Ingredient {ingredient_id} not found on recipe {recipe_id}."
            )
        conn.execute(
            "DELETE FROM Recipe_Ingredient_Alternatives WHERE recipe_ingredient_id = ?;",
            (ingredient_id,),
        )
        conn.execute("DELETE FROM Recipe_Ingredients WHERE id = ?;", (ingredient_id,))
        conn.execute("UPDATE Recipes SET updated_at = ? WHERE id = ?;", (_utc_now_str(), recipe_id))
        updated = conn.execute("SELECT * FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        return _serialize_recipe(conn, updated, inventory_map)


def add_alternative(
    recipe_id: int,
    ingredient_id: int,
    payload: RecipeAlternativeCreate,
) -> dict[str, Any]:
    """Links an alternative product to a recipe ingredient."""
    with db_transaction() as conn:
        ing = conn.execute(
            "SELECT id, product_id FROM Recipe_Ingredients WHERE id = ? AND recipe_id = ?;",
            (ingredient_id, recipe_id),
        ).fetchone()
        if not ing:
            raise NotFoundException(
                f"Ingredient {ingredient_id} not found on recipe {recipe_id}."
            )
        if int(ing["product_id"]) == payload.alternative_product_id:
            raise ConflictException("Alternative product cannot match the primary ingredient.")
        _validate_products_exist(conn, [payload.alternative_product_id])

        dup = conn.execute(
            """
            SELECT id FROM Recipe_Ingredient_Alternatives
            WHERE recipe_ingredient_id = ? AND alternative_product_id = ?;
            """,
            (ingredient_id, payload.alternative_product_id),
        ).fetchone()
        if dup:
            raise ConflictException("This alternative product is already linked.")

        conn.execute(
            """
            INSERT INTO Recipe_Ingredient_Alternatives (recipe_ingredient_id, alternative_product_id, approved)
            VALUES (?, ?, ?);
            """,
            (ingredient_id, payload.alternative_product_id, 1 if payload.approved else 0),
        )
        conn.execute("UPDATE Recipes SET updated_at = ? WHERE id = ?;", (_utc_now_str(), recipe_id))
        updated = conn.execute("SELECT * FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        return _serialize_recipe(conn, updated, inventory_map)


def update_alternative_approval(
    recipe_id: int,
    ingredient_id: int,
    alternative_id: int,
    payload: RecipeAlternativeUpdate,
) -> dict[str, Any]:
    """Approves or disapproves an alternative ingredient mapping."""
    with db_transaction() as conn:
        row = conn.execute(
            """
            SELECT ria.id
            FROM Recipe_Ingredient_Alternatives ria
            JOIN Recipe_Ingredients ri ON ri.id = ria.recipe_ingredient_id
            WHERE ria.id = ? AND ri.id = ? AND ri.recipe_id = ?;
            """,
            (alternative_id, ingredient_id, recipe_id),
        ).fetchone()
        if not row:
            raise NotFoundException(
                f"Alternative {alternative_id} not found on recipe {recipe_id} ingredient {ingredient_id}."
            )
        conn.execute(
            "UPDATE Recipe_Ingredient_Alternatives SET approved = ? WHERE id = ?;",
            (1 if payload.approved else 0, alternative_id),
        )
        conn.execute("UPDATE Recipes SET updated_at = ? WHERE id = ?;", (_utc_now_str(), recipe_id))
        updated = conn.execute("SELECT * FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        return _serialize_recipe(conn, updated, inventory_map)


def remove_alternative(recipe_id: int, ingredient_id: int, alternative_id: int) -> dict[str, Any]:
    """Deletes an alternative product mapping from a recipe ingredient."""
    with db_transaction() as conn:
        row = conn.execute(
            """
            SELECT ria.id
            FROM Recipe_Ingredient_Alternatives ria
            JOIN Recipe_Ingredients ri ON ri.id = ria.recipe_ingredient_id
            WHERE ria.id = ? AND ri.id = ? AND ri.recipe_id = ?;
            """,
            (alternative_id, ingredient_id, recipe_id),
        ).fetchone()
        if not row:
            raise NotFoundException(f"Alternative {alternative_id} not found.")
        conn.execute("DELETE FROM Recipe_Ingredient_Alternatives WHERE id = ?;", (alternative_id,))
        conn.execute("UPDATE Recipes SET updated_at = ? WHERE id = ?;", (_utc_now_str(), recipe_id))
        updated = conn.execute("SELECT * FROM Recipes WHERE id = ?;", (recipe_id,)).fetchone()
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        return _serialize_recipe(conn, updated, inventory_map)


# ==============================================================================
# Combo Financial Math (Scenario A vs Scenario B) & Optimization Engine
# ==============================================================================


def _compute_financial_scenarios(
    *,
    selected_options: list[dict[str, Any]],
    discount_pct: float,
    suggested_price: float,
    cannibalization_rate: float,
) -> dict[str, Any]:
    """
    Deterministic financial comparison for one recipe combo:
    Scenario A (baseline individual sales without combo) vs
    Scenario B (combo offer with explicit cannibalization & spoilage avoidance).
    """
    total_cost = round(sum(opt["quantity"] * opt["unit_cost"] for opt in selected_options), 2)
    normal_price = round(sum(opt["quantity"] * opt["selling_price"] for opt in selected_options), 2)
    combo_unit_profit = round(suggested_price - total_cost, 2)

    at_risk_options = [opt for opt in selected_options if opt["is_at_risk"]]
    min_remaining_days = min((opt["remaining_days"] for opt in at_risk_options), default=7)
    horizon_days = max(1, min_remaining_days + 1)

    max_feasible_combos = min(
        int(math.floor(opt["sellable_stock"] / opt["quantity"]))
        for opt in selected_options
        if opt["quantity"] > 0
    )

    # Scenario A: baseline expected individual sales before expiry horizon
    baseline_profit = 0.0
    baseline_spoilage_loss = 0.0
    baseline_unsold_by_pid: dict[int, float] = {}
    baseline_sold_by_pid: dict[int, float] = {}
    total_at_risk_units = 0.0

    for opt in selected_options:
        pid = opt["product_id"]
        daily_rate = opt["forecast_daily_sales"]
        if opt["is_at_risk"]:
            at_risk_qty = opt["at_risk_quantity"]
            total_at_risk_units += at_risk_qty
            sold_indiv = min(at_risk_qty, round(daily_rate * horizon_days, 2))
            unsold_indiv = round(max(0.0, at_risk_qty - sold_indiv), 2)
        else:
            sold_indiv = min(opt["sellable_stock"], round(daily_rate * horizon_days, 2))
            unsold_indiv = 0.0

        baseline_sold_by_pid[pid] = sold_indiv
        baseline_unsold_by_pid[pid] = unsold_indiv
        baseline_profit += sold_indiv * (opt["selling_price"] - opt["unit_cost"])
        baseline_spoilage_loss += unsold_indiv * opt["unit_cost"]

    baseline_outcome = round(baseline_profit - baseline_spoilage_loss, 2)

    # Scenario B: expected combo demand (never exceeding bottleneck sellable stock)
    target_combo_capacity = max(
        [
            int(math.floor(baseline_unsold_by_pid.get(opt["product_id"], 0.0) / opt["quantity"]))
            for opt in at_risk_options
            if opt["quantity"] > 0
        ]
        or [0]
    )
    avg_base_combos = sum(
        opt["forecast_daily_sales"] / opt["quantity"]
        for opt in selected_options
        if opt["quantity"] > 0
    ) / max(1, len(selected_options))

    elasticity_lift = 1.0 + (discount_pct / 100.0) * 1.8
    urgency_visibility_boost = 0.35 if min_remaining_days <= 2 else 0.2
    raw_demand = avg_base_combos * horizon_days * (elasticity_lift + urgency_visibility_boost)

    # When historical sales velocity is zero (new product / low history), use a conservative
    # promotional estimate capped at 1..min(2, target_combo_capacity) and mark confidence 'low'.
    if raw_demand <= 0 and target_combo_capacity > 0:
        raw_demand = min(2.0, float(target_combo_capacity))

    # Avoid exceeding actual unsold risk capacity + modest full-price cannibalized demand
    demand_ceiling = max(float(target_combo_capacity), raw_demand)
    expected_combo_demand = round(
        min(float(max_feasible_combos), max(0.0, min(raw_demand, demand_ceiling))),
        2,
    )
    if expected_combo_demand < 1.0 and max_feasible_combos >= 1 and total_at_risk_units > 0:
        expected_combo_demand = 1.0

    # Apply cannibalization explicitly: portion of combo buyers who would otherwise buy standalone
    has_standalone_demand = sum(baseline_sold_by_pid.values()) > 0
    effective_cannib_rate = cannibalization_rate if has_standalone_demand else min(cannibalization_rate, 0.15)
    cannibalized_combos = round(expected_combo_demand * effective_cannib_rate, 2)
    incremental_combos = round(max(0.0, expected_combo_demand - cannibalized_combos), 2)

    expected_revenue = round(expected_combo_demand * suggested_price, 2)
    expected_profit = round(expected_combo_demand * combo_unit_profit, 2)

    # Spoilage avoided strictly from incremental clearance of baseline unsold at-risk stock
    expected_loss_avoided = 0.0
    expected_unsold_after_combo = 0.0
    for opt in at_risk_options:
        pid = opt["product_id"]
        baseline_unsold = baseline_unsold_by_pid.get(pid, 0.0)
        cleared_at_risk = min(baseline_unsold, round(incremental_combos * opt["quantity"], 2))
        remaining_unsold = round(max(0.0, baseline_unsold - cleared_at_risk), 2)
        expected_loss_avoided += cleared_at_risk * opt["unit_cost"]
        expected_unsold_after_combo += remaining_unsold

    expected_loss_avoided = round(expected_loss_avoided, 2)
    expected_unsold_after_combo = round(expected_unsold_after_combo, 2)

    margin_dilution_from_cannibalization = round(
        cannibalized_combos * max(0.0, normal_price - suggested_price), 2
    )
    incremental_benefit = round(
        (incremental_combos * combo_unit_profit)
        + expected_loss_avoided
        - margin_dilution_from_cannibalization,
        2,
    )
    combo_outcome = round(baseline_outcome + incremental_benefit, 2)

    confidence_levels = [opt["confidence_level"] for opt in selected_options]
    if all(lvl == "high" for lvl in confidence_levels):
        confidence_level = "high"
    elif any(lvl == "high" for lvl in confidence_levels) or any(lvl == "medium" for lvl in confidence_levels):
        confidence_level = "medium"
    else:
        confidence_level = "low"

    return {
        "total_cost": total_cost,
        "normal_price": normal_price,
        "suggested_price": round(suggested_price, 2),
        "discount_percentage": round(discount_pct, 2),
        "combo_profit": combo_unit_profit,
        "max_feasible_combos": max_feasible_combos,
        "expected_combo_demand": expected_combo_demand,
        "expected_revenue": expected_revenue,
        "expected_profit": expected_profit,
        "expected_loss_avoided": expected_loss_avoided,
        "expected_unsold_quantity": expected_unsold_after_combo,
        "baseline_outcome": baseline_outcome,
        "combo_outcome": combo_outcome,
        "incremental_benefit": incremental_benefit,
        "confidence_level": confidence_level,
        "min_remaining_days": min_remaining_days,
    }


def _pick_target_discount_and_price(
    selected_options: list[dict[str, Any]],
) -> tuple[float, float] | None:
    """Computes an urgency-scaled discount strictly keeping suggested_price > total_cost."""
    total_cost = sum(opt["quantity"] * opt["unit_cost"] for opt in selected_options)
    normal_price = sum(opt["quantity"] * opt["selling_price"] for opt in selected_options)
    if normal_price <= total_cost or normal_price <= 0:
        return None

    min_days = min((opt["remaining_days"] for opt in selected_options if opt["is_at_risk"]), default=7)
    if min_days <= 1:
        desired_discount = 20.0
    elif min_days <= 2:
        desired_discount = 15.0
    elif min_days <= 3:
        desired_discount = 12.0
    else:
        desired_discount = 8.0

    max_margin_pct = ((normal_price - total_cost) / normal_price) * 100.0
    # Leave at least 15% of unit margin headroom (or min 1 currency unit if small) so combo stays profitable
    safe_cap_pct = max(0.0, max_margin_pct * 0.75)
    applied_discount = round(min(desired_discount, safe_cap_pct), 2)
    if applied_discount < 2.0 and max_margin_pct >= 3.0:
        applied_discount = round(max_margin_pct * 0.5, 2)
    if applied_discount <= 0:
        return None

    suggested_price = round(normal_price * (1.0 - applied_discount / 100.0), 2)
    if suggested_price <= total_cost:
        return None
    actual_discount = round(((normal_price - suggested_price) / normal_price) * 100.0, 2)
    return actual_discount, suggested_price


def _build_option_for_product(
    product_info: dict[str, Any],
    required_quantity: float,
    unit: str,
    *,
    is_alternative: bool = False,
) -> dict[str, Any] | None:
    if product_info["sellable_stock"] < required_quantity or not product_info["sellable_batches"]:
        return None
    batch = product_info["nearest_batch"]
    if not batch or not batch["sell_allowed"]:
        return None

    unit_cost = _safe_float(batch["purchase_cost"], product_info["cost_price"])
    selling_price = product_info["selling_price"]
    return {
        "product_id": product_info["product_id"],
        "product_name": product_info["name"],
        "sku": product_info["sku"],
        "batch_id": batch["id"],
        "batch_number": batch["batch_number"],
        "expiry_date": batch["expiry_date"],
        "remaining_days": batch["remaining_days"],
        "quantity": round(required_quantity, 2),
        "unit": unit,
        "unit_cost": round(unit_cost, 2),
        "selling_price": round(selling_price, 2),
        "sellable_stock": product_info["sellable_stock"],
        "at_risk_quantity": product_info["at_risk_quantity"],
        "is_at_risk": product_info["is_at_risk"],
        "is_alternative": is_alternative,
        "forecast_daily_sales": product_info["forecast_daily_sales"],
        "confidence_level": product_info["confidence_level"],
    }


def _generate_recipe_combo_candidates(
    conn: Any,
    inventory_map: dict[int, dict[str, Any]],
    *,
    expiry_window_days: int,
    max_combos_per_recipe: int,
    cannibalization_rate: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Builds ranked valid combos from stored recipes and surfaces low-stock warnings."""
    recipe_rows = conn.execute("SELECT * FROM Recipes ORDER BY id ASC;").fetchall()
    warnings: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []

    for rrow in recipe_rows:
        recipe_id = int(rrow["id"])
        ing_rows = conn.execute(
            """
            SELECT id, product_id, required_quantity, unit, is_optional
            FROM Recipe_Ingredients
            WHERE recipe_id = ?
            ORDER BY id ASC;
            """,
            (recipe_id,),
        ).fetchall()
        if not ing_rows:
            continue

        # Collect supply options per ingredient slot: primary + approved alternatives ONLY
        slot_options: list[tuple[bool, list[dict[str, Any]]]] = []
        missing_required: list[str] = []

        for irow in ing_rows:
            ing_id = int(irow["id"])
            primary_pid = int(irow["product_id"])
            req_qty = _safe_float(irow["required_quantity"])
            unit = irow["unit"]
            is_optional = bool(irow["is_optional"])

            options_for_slot: list[dict[str, Any]] = []
            primary_info = inventory_map.get(primary_pid)
            if primary_info:
                opt = _build_option_for_product(primary_info, req_qty, unit, is_alternative=False)
                if opt:
                    options_for_slot.append(opt)

            alt_rows = conn.execute(
                """
                SELECT alternative_product_id
                FROM Recipe_Ingredient_Alternatives
                WHERE recipe_ingredient_id = ? AND approved = 1
                ORDER BY id ASC;
                """,
                (ing_id,),
            ).fetchall()
            for arow in alt_rows:
                alt_pid = int(arow["alternative_product_id"])
                alt_info = inventory_map.get(alt_pid)
                if alt_info:
                    opt = _build_option_for_product(alt_info, req_qty, unit, is_alternative=True)
                    if opt:
                        options_for_slot.append(opt)

            # Prioritize expiry-risk options first, then FEFO earliest expiry
            options_for_slot.sort(
                key=lambda o: (0 if o["is_at_risk"] else 1, o["remaining_days"], 1 if o["is_alternative"] else 0)
            )

            if not options_for_slot and not is_optional:
                pname = primary_info["name"] if primary_info else f"Product #{primary_pid}"
                missing_required.append(pname)
            slot_options.append((is_optional, options_for_slot))

        if missing_required:
            warnings.append(
                {
                    "recipe_id": recipe_id,
                    "recipe_name": rrow["name"],
                    "reason": f"Insufficient non-expired stock for required ingredient(s): {', '.join(missing_required)}",
                }
            )
            continue

        # Build subsets: all slots AND subsets omitting optional ingredients (when non-empty)
        required_indices = [idx for idx, (is_opt, opts) in enumerate(slot_options) if not is_opt and opts]
        optional_indices = [idx for idx, (is_opt, opts) in enumerate(slot_options) if is_opt and opts]

        index_subsets: list[list[int]] = []
        full_indices = [idx for idx, (_, opts) in enumerate(slot_options) if opts]
        if len(full_indices) >= 2:
            index_subsets.append(full_indices)
        # Also test dropping optional non-at-risk extras or keeping at least 2 slots
        if optional_indices and len(required_indices) >= 2:
            index_subsets.append(required_indices)
        elif len(optional_indices) >= 2:
            for opt_idx in optional_indices:
                subset = sorted(required_indices + [opt_idx])
                if len(subset) >= 2 and subset not in index_subsets:
                    index_subsets.append(subset)

        seen_product_tuples: set[tuple[int, ...]] = set()
        recipe_candidates: list[dict[str, Any]] = []

        for subset in index_subsets:
            per_slot_choices = [slot_options[idx][1][:2] for idx in subset]
            for combo_tuple in itertools.product(*per_slot_choices):
                pid_signature = tuple(sorted(item["product_id"] for item in combo_tuple))
                if len(set(pid_signature)) != len(pid_signature):
                    continue
                if pid_signature in seen_product_tuples:
                    continue

                selected = list(combo_tuple)
                if not any(item["is_at_risk"] for item in selected):
                    continue

                seen_product_tuples.add(pid_signature)
                pricing = _pick_target_discount_and_price(selected)
                if pricing is None:
                    continue
                discount_pct, suggested_price = pricing

                metrics = _compute_financial_scenarios(
                    selected_options=selected,
                    discount_pct=discount_pct,
                    suggested_price=suggested_price,
                    cannibalization_rate=cannibalization_rate,
                )
                if metrics["incremental_benefit"] <= 0 or metrics["combo_profit"] <= 0:
                    continue

                at_risk_names = [item["product_name"] for item in selected if item["is_at_risk"]]
                alt_names = [item["product_name"] for item in selected if item["is_alternative"]]
                suffix = f" ({' + '.join(alt_names)} Alt)" if alt_names else ""
                combo_name = f"{rrow['name']} Combo{suffix}"
                if len(seen_product_tuples) > 1 and not alt_names:
                    combo_name = f"{rrow['name']} Core Combo"

                reason = (
                    f"Moves expiring {', '.join(at_risk_names)} (within {expiry_window_days}d window; "
                    f"nearest expiry in {metrics['min_remaining_days']}d) paired into '{rrow['name']}'. "
                    f"Improves expected outcome by +{metrics['incremental_benefit']:.2f} "
                    f"vs standalone sales while preserving {metrics['combo_profit']:.2f}/combo profit."
                )

                recipe_candidates.append(
                    {
                        "recipe_id": recipe_id,
                        "recipe_name": rrow["name"],
                        "combo_name": combo_name,
                        "expiry_window_days": expiry_window_days,
                        **metrics,
                        "recommendation_reason": reason,
                        "ai_explanation": "",
                        "status": "Recommended",
                        "items": selected,
                    }
                )

        recipe_candidates.sort(
            key=lambda c: (c["incremental_benefit"], c["expected_loss_avoided"], -c["min_remaining_days"]),
            reverse=True,
        )
        candidates.extend(recipe_candidates[:max_combos_per_recipe])

    candidates.sort(
        key=lambda c: (c["incremental_benefit"], c["expected_loss_avoided"]),
        reverse=True,
    )
    return candidates, warnings


def _generate_optional_ai_explanation(combo_payload: dict[str, Any]) -> str:
    """Calls Groq only for text explanation when requested & configured; falls back gracefully."""
    if not groq_service.get_status().get("configured"):
        return combo_payload["recommendation_reason"]
    try:
        parsed, _meta = groq_service.generate_structured_json(
            system_prompt=RECIPE_COMBO_SYSTEM_PROMPT,
            user_prompt=build_recipe_combo_prompt(combo_payload),
            response_model=GroqRecipeComboExplanation,
            task_name="recipe_combo_explanation",
        )
        return f"{parsed.explanation} Merchandising tip: {parsed.promotional_angle}"
    except Exception as exc:
        logger.warning("Groq recipe combo explanation skipped/fallback: %s", exc)
        return combo_payload["recommendation_reason"]


def _expire_stale_combos(conn: Any) -> int:
    """Marks existing open combos as Expired if any item batch is now expired or out of stock."""
    open_rows = conn.execute(
        """
        SELECT id FROM Recipe_Combos
        WHERE status IN ('Recommended', 'Pending Approval', 'Approved', 'Active');
        """
    ).fetchall()
    expired_count = 0
    for crow in open_rows:
        cid = int(crow["id"])
        item_rows = conn.execute(
            """
            SELECT rci.product_id, rci.batch_id, rci.quantity,
                   b.expiry_date AS current_expiry, b.quantity AS batch_qty
            FROM Recipe_Combo_Items rci
            LEFT JOIN Batches b ON b.id = rci.batch_id
            WHERE rci.combo_id = ?;
            """,
            (cid,),
        ).fetchall()

        invalid = False
        for irow in item_rows:
            if irow["batch_id"] is None or irow["current_expiry"] is None:
                invalid = True
                break
            rem = calculate_remaining_days(irow["current_expiry"])
            if rem < 0 or _safe_float(irow["batch_qty"]) < _safe_float(irow["quantity"]):
                invalid = True
                break
        if invalid:
            conn.execute(
                "UPDATE Recipe_Combos SET status = 'Expired', updated_at = ? WHERE id = ?;",
                (_utc_now_str(), cid),
            )
            expired_count += 1
    return expired_count


def _serialize_combo_row(
    conn: Any,
    combo_row: Any,
    inventory_map: dict[int, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    cid = int(combo_row["id"])
    rid = int(combo_row["recipe_id"])
    rrow = conn.execute("SELECT name, description FROM Recipes WHERE id = ?;", (rid,)).fetchone()

    item_rows = conn.execute(
        """
        SELECT rci.*, p.name AS product_name, p.sku,
               COALESCE(ri.unit, 'units') AS unit,
               b.batch_number, b.quantity AS batch_quantity, b.expiry_date AS live_expiry_date
        FROM Recipe_Combo_Items rci
        JOIN Products p ON p.id = rci.product_id
        LEFT JOIN Recipe_Ingredients ri ON ri.recipe_id = ? AND ri.product_id = rci.product_id
        LEFT JOIN Batches b ON b.id = rci.batch_id
        WHERE rci.combo_id = ?
        ORDER BY rci.id ASC;
        """,
        (rid, cid),
    ).fetchall()

    items: list[dict[str, Any]] = []
    for irow in item_rows:
        exp_date = irow["live_expiry_date"] or irow["expiry_date"]
        rem_days = calculate_remaining_days(exp_date) if exp_date else None
        pid = int(irow["product_id"])
        inv = inventory_map.get(pid) if inventory_map else None
        items.append(
            {
                "id": int(irow["id"]),
                "product_id": pid,
                "product_name": irow["product_name"],
                "sku": irow["sku"],
                "unit": irow["unit"],
                "batch_id": int(irow["batch_id"]) if irow["batch_id"] is not None else None,
                "batch_number": irow["batch_number"],
                "quantity": _safe_float(irow["quantity"]),
                "unit_cost": _safe_float(irow["unit_cost"]),
                "selling_price": _safe_float(irow["selling_price"]),
                "expiry_date": exp_date,
                "remaining_days": rem_days,
                "sell_allowed": (rem_days >= 0) if rem_days is not None else False,
                "batch_available_quantity": _safe_float(irow["batch_quantity"]),
                "sellable_stock": inv["sellable_stock"] if inv else _safe_float(irow["batch_quantity"]),
                "is_at_risk": bool(irow["is_at_risk"]),
            }
        )

    total_cost = _safe_float(combo_row["total_cost"])
    suggested_price = _safe_float(combo_row["suggested_price"])
    combo_profit = round(suggested_price - total_cost, 2)

    return {
        "id": cid,
        "recipe_id": rid,
        "recipe_name": rrow["name"] if rrow else f"Recipe #{rid}",
        "recipe_description": rrow["description"] if rrow else "",
        "combo_name": combo_row["combo_name"],
        "total_cost": total_cost,
        "normal_price": _safe_float(combo_row["normal_price"]),
        "suggested_price": suggested_price,
        "discount_percentage": _safe_float(combo_row["discount_percentage"]),
        "combo_profit": combo_profit,
        "expected_combo_demand": _safe_float(combo_row["expected_combo_demand"]),
        "expected_revenue": _safe_float(combo_row["expected_revenue"]),
        "expected_profit": _safe_float(combo_row["expected_profit"]),
        "expected_loss_avoided": _safe_float(combo_row["expected_loss_avoided"]),
        "expected_unsold_quantity": _safe_float(combo_row["expected_unsold_quantity"]),
        "baseline_outcome": _safe_float(combo_row["baseline_outcome"]),
        "combo_outcome": _safe_float(combo_row["combo_outcome"]),
        "incremental_benefit": _safe_float(combo_row["incremental_benefit"]),
        "confidence_level": combo_row["confidence_level"],
        "recommendation_reason": combo_row["recommendation_reason"],
        "ai_explanation": combo_row["ai_explanation"],
        "status": combo_row["status"],
        "approved_by": int(combo_row["approved_by"]) if combo_row["approved_by"] is not None else None,
        "approved_at": combo_row["approved_at"],
        "created_at": combo_row["created_at"],
        "updated_at": combo_row["updated_at"],
        "items": items,
    }


def run_recipe_combo_optimization(payload: RecipeComboOptimizeRequest) -> dict[str, Any]:
    """Runs expiry-based recipe matching, Scenario A/B evaluation, and persists combos."""
    with db_transaction() as conn:
        expired_stale_count = _expire_stale_combos(conn)
        inventory_map = _load_product_inventory_map(conn, payload.expiry_window_days)
        candidates, warnings = _generate_recipe_combo_candidates(
            conn,
            inventory_map,
            expiry_window_days=payload.expiry_window_days,
            max_combos_per_recipe=payload.max_combos_per_recipe,
            cannibalization_rate=payload.cannibalization_rate,
        )

        # Clear unreviewed Recommended combos before persisting fresh ranked ones
        # Preserves Approved, Active, Pending Approval, Rejected, and Expired audit history
        stale_rec_rows = conn.execute(
            "SELECT id FROM Recipe_Combos WHERE status = 'Recommended';"
        ).fetchall()
        for srow in stale_rec_rows:
            conn.execute("DELETE FROM Recipe_Combo_Items WHERE combo_id = ?;", (int(srow["id"]),))
        conn.execute("DELETE FROM Recipe_Combos WHERE status = 'Recommended';")

        now = _utc_now_str()
        persisted_combos: list[dict[str, Any]] = []
        for cand in candidates:
            ai_text = (
                _generate_optional_ai_explanation(cand)
                if payload.include_ai
                else ""
            )
            cursor = conn.execute(
                """
                INSERT INTO Recipe_Combos (
                    recipe_id, combo_name, total_cost, normal_price, suggested_price,
                    discount_percentage, expected_combo_demand, expected_revenue,
                    expected_profit, expected_loss_avoided, expected_unsold_quantity,
                    baseline_outcome, combo_outcome, incremental_benefit,
                    confidence_level, recommendation_reason, ai_explanation,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Recommended', ?, ?);
                """,
                (
                    cand["recipe_id"],
                    cand["combo_name"],
                    cand["total_cost"],
                    cand["normal_price"],
                    cand["suggested_price"],
                    cand["discount_percentage"],
                    cand["expected_combo_demand"],
                    cand["expected_revenue"],
                    cand["expected_profit"],
                    cand["expected_loss_avoided"],
                    cand["expected_unsold_quantity"],
                    cand["baseline_outcome"],
                    cand["combo_outcome"],
                    cand["incremental_benefit"],
                    cand["confidence_level"],
                    cand["recommendation_reason"],
                    ai_text,
                    now,
                    now,
                ),
            )
            combo_id = int(cursor.lastrowid)
            for item in cand["items"]:
                conn.execute(
                    """
                    INSERT INTO Recipe_Combo_Items (
                        combo_id, product_id, batch_id, quantity, unit_cost,
                        selling_price, expiry_date, is_at_risk
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        combo_id,
                        item["product_id"],
                        item["batch_id"],
                        item["quantity"],
                        item["unit_cost"],
                        item["selling_price"],
                        item["expiry_date"],
                        1 if item["is_at_risk"] else 0,
                    ),
                )
            crow = conn.execute("SELECT * FROM Recipe_Combos WHERE id = ?;", (combo_id,)).fetchone()
            persisted_combos.append(_serialize_combo_row(conn, crow, inventory_map))

        expiry_risk_products = [
            {
                "product_id": p["product_id"],
                "sku": p["sku"],
                "name": p["name"],
                "sellable_stock": p["sellable_stock"],
                "at_risk_quantity": p["at_risk_quantity"],
                "nearest_remaining_days": p["nearest_remaining_days"],
                "estimated_unsold_quantity": p["estimated_unsold_quantity"],
                "potential_expiry_loss": p["potential_expiry_loss"],
                "confidence_level": p["confidence_level"],
            }
            for p in inventory_map.values()
            if p["is_at_risk"]
        ]

        return {
            "expiry_window_days": payload.expiry_window_days,
            "expired_combos_marked": expired_stale_count,
            "expiry_risk_products_count": len(expiry_risk_products),
            "expiry_risk_products": expiry_risk_products,
            "generated_combos_count": len(persisted_combos),
            "combos": persisted_combos,
            "warnings": warnings,
        }


def list_recipe_combos(status_filter: str | None = None) -> list[dict[str, Any]]:
    """Lists generated recipe combos, automatically flagging any newly expired ones."""
    with db_transaction() as conn:
        _expire_stale_combos(conn)
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        if status_filter:
            rows = conn.execute(
                "SELECT * FROM Recipe_Combos WHERE status = ? ORDER BY incremental_benefit DESC, id DESC;",
                (status_filter,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM Recipe_Combos ORDER BY incremental_benefit DESC, id DESC;"
            ).fetchall()
        return [_serialize_combo_row(conn, row, inventory_map) for row in rows]


def get_recipe_combo_by_id(combo_id: int) -> dict[str, Any]:
    """Fetches detailed breakdown, Scenario A/B metrics, and batch links for one combo."""
    with db_transaction() as conn:
        _expire_stale_combos(conn)
        row = conn.execute("SELECT * FROM Recipe_Combos WHERE id = ?;", (combo_id,)).fetchone()
        if not row:
            raise NotFoundException(f"Recipe combo {combo_id} not found.")
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        return _serialize_combo_row(conn, row, inventory_map)


def update_recipe_combo(combo_id: int, payload: RecipeComboUpdate) -> dict[str, Any]:
    """Updates combo price/name/reason and recalculates deterministic financial scenarios."""
    with db_transaction() as conn:
        row = conn.execute("SELECT * FROM Recipe_Combos WHERE id = ?;", (combo_id,)).fetchone()
        if not row:
            raise NotFoundException(f"Recipe combo {combo_id} not found.")
        if row["status"] == "Expired":
            raise AppException(
                message="Cannot edit an expired recipe combo.",
                status_code=status.HTTP_409_CONFLICT,
                code="COMBO_EXPIRED",
            )

        inventory_map = _load_product_inventory_map(conn, expiry_window_days=7)
        serialized = _serialize_combo_row(conn, row, inventory_map)
        new_name = payload.combo_name.strip() if payload.combo_name is not None else row["combo_name"]
        new_reason = (
            payload.recommendation_reason.strip()
            if payload.recommendation_reason is not None
            else row["recommendation_reason"]
        )
        new_price = (
            round(float(payload.suggested_price), 2)
            if payload.suggested_price is not None
            else _safe_float(row["suggested_price"])
        )

        total_cost = _safe_float(row["total_cost"])
        normal_price = _safe_float(row["normal_price"])
        if new_price <= total_cost:
            raise AppException(
                message=f"Suggested combo price ({new_price:.2f}) must exceed total cost ({total_cost:.2f}).",
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_COMBO_PRICE",
            )

        new_discount = (
            round(max(0.0, ((normal_price - new_price) / normal_price) * 100.0), 2)
            if normal_price > 0
            else 0.0
        )

        # Recompute Scenario B metrics using updated price if combo items link to inventory
        selected_options: list[dict[str, Any]] = []
        for item in serialized["items"]:
            pinfo = inventory_map.get(item["product_id"])
            if not pinfo:
                continue
            selected_options.append(
                {
                    "product_id": item["product_id"],
                    "quantity": item["quantity"],
                    "unit_cost": item["unit_cost"],
                    "selling_price": item["selling_price"],
                    "sellable_stock": pinfo["sellable_stock"],
                    "at_risk_quantity": pinfo["at_risk_quantity"],
                    "remaining_days": item["remaining_days"] if item["remaining_days"] is not None else 3,
                    "is_at_risk": item["is_at_risk"],
                    "forecast_daily_sales": pinfo["forecast_daily_sales"],
                    "confidence_level": pinfo["confidence_level"],
                }
            )

        if selected_options:
            recalc = _compute_financial_scenarios(
                selected_options=selected_options,
                discount_pct=new_discount,
                suggested_price=new_price,
                cannibalization_rate=0.25,
            )
            conn.execute(
                """
                UPDATE Recipe_Combos
                SET combo_name = ?, suggested_price = ?, discount_percentage = ?,
                    expected_combo_demand = ?, expected_revenue = ?, expected_profit = ?,
                    expected_loss_avoided = ?, expected_unsold_quantity = ?,
                    baseline_outcome = ?, combo_outcome = ?, incremental_benefit = ?,
                    recommendation_reason = ?, updated_at = ?
                WHERE id = ?;
                """,
                (
                    new_name,
                    new_price,
                    new_discount,
                    recalc["expected_combo_demand"],
                    recalc["expected_revenue"],
                    recalc["expected_profit"],
                    recalc["expected_loss_avoided"],
                    recalc["expected_unsold_quantity"],
                    recalc["baseline_outcome"],
                    recalc["combo_outcome"],
                    recalc["incremental_benefit"],
                    new_reason,
                    _utc_now_str(),
                    combo_id,
                ),
            )
        else:
            demand = _safe_float(row["expected_combo_demand"])
            exp_rev = round(demand * new_price, 2)
            exp_profit = round(demand * (new_price - total_cost), 2)
            conn.execute(
                """
                UPDATE Recipe_Combos
                SET combo_name = ?, suggested_price = ?, discount_percentage = ?,
                    expected_revenue = ?, expected_profit = ?,
                    recommendation_reason = ?, updated_at = ?
                WHERE id = ?;
                """,
                (new_name, new_price, new_discount, exp_rev, exp_profit, new_reason, _utc_now_str(), combo_id),
            )

        updated = conn.execute("SELECT * FROM Recipe_Combos WHERE id = ?;", (combo_id,)).fetchone()
        return _serialize_combo_row(conn, updated, inventory_map)


def update_recipe_combo_status(
    combo_id: int,
    payload: RecipeComboStatusUpdate,
    user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Updates approval / activation lifecycle status with safety and expiry guards."""
    with db_transaction() as conn:
        _expire_stale_combos(conn)
        row = conn.execute("SELECT * FROM Recipe_Combos WHERE id = ?;", (combo_id,)).fetchone()
        if not row:
            raise NotFoundException(f"Recipe combo {combo_id} not found.")

        current_status = row["status"]
        target_status = payload.status

        if current_status == "Expired" and target_status in ("Approved", "Active"):
            raise AppException(
                message="Cannot approve or activate a combo containing expired or depleted batches.",
                status_code=status.HTTP_409_CONFLICT,
                code="COMBO_EXPIRED",
            )

        # Approval gate: an unapproved combo cannot jump straight to Active
        if target_status == "Active" and current_status not in ("Approved", "Active"):
            raise AppException(
                message="Combo activation requires owner/manager approval first (status must be 'Approved').",
                status_code=status.HTTP_409_CONFLICT,
                code="APPROVAL_REQUIRED_FOR_ACTIVATION",
            )

        if target_status in ("Approved", "Active"):
            # Re-verify every linked batch is non-expired and has stock before approving/activating
            items = conn.execute(
                """
                SELECT rci.product_id, rci.batch_id, rci.quantity, p.name AS product_name,
                       b.expiry_date, b.quantity AS batch_qty
                FROM Recipe_Combo_Items rci
                JOIN Products p ON p.id = rci.product_id
                LEFT JOIN Batches b ON b.id = rci.batch_id
                WHERE rci.combo_id = ?;
                """,
                (combo_id,),
            ).fetchall()
            for item in items:
                if item["batch_id"] is None or item["expiry_date"] is None:
                    raise AppException(
                        message=f"Missing valid batch for {item['product_name']}.",
                        status_code=status.HTTP_409_CONFLICT,
                        code="COMBO_BATCH_MISSING",
                    )
                if calculate_remaining_days(item["expiry_date"]) < 0:
                    conn.execute(
                        "UPDATE Recipe_Combos SET status = 'Expired', updated_at = ? WHERE id = ?;",
                        (_utc_now_str(), combo_id),
                    )
                    raise AppException(
                        message=f"Batch for {item['product_name']} has expired; combo marked Expired.",
                        status_code=status.HTTP_409_CONFLICT,
                        code="COMBO_EXPIRED",
                    )
                if _safe_float(item["batch_qty"]) < _safe_float(item["quantity"]):
                    raise AppException(
                        message=f"Insufficient remaining batch stock for {item['product_name']}.",
                        status_code=status.HTTP_409_CONFLICT,
                        code="INSUFFICIENT_STOCK",
                    )

        approved_by = row["approved_by"]
        approved_at = row["approved_at"]
        if target_status in ("Approved", "Active"):
            approved_by = int(user["id"]) if user and user.get("id") is not None else approved_by
            approved_at = approved_at or _utc_now_str()

        now = _utc_now_str()
        conn.execute(
            """
            UPDATE Recipe_Combos
            SET status = ?, approved_by = ?, approved_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (target_status, approved_by, approved_at, now, combo_id),
        )
        updated = conn.execute("SELECT * FROM Recipe_Combos WHERE id = ?;", (combo_id,)).fetchone()
        inventory_map = _load_product_inventory_map(conn, expiry_window_days=3)
        return _serialize_combo_row(conn, updated, inventory_map)


def get_recipe_dashboard_summary(expiry_window_days: int = 3) -> dict[str, Any]:
    """Returns live dashboard metrics, expiry-risk products, recipes, and combos from DB."""
    with db_transaction() as conn:
        _expire_stale_combos(conn)
        inventory_map = _load_product_inventory_map(conn, expiry_window_days)

        recipe_rows = conn.execute("SELECT * FROM Recipes ORDER BY id DESC;").fetchall()
        recipes = [_serialize_recipe(conn, row, inventory_map) for row in recipe_rows]

        combo_rows = conn.execute(
            "SELECT * FROM Recipe_Combos ORDER BY incremental_benefit DESC, id DESC;"
        ).fetchall()
        combos = [_serialize_combo_row(conn, row, inventory_map) for row in combo_rows]

        # Estimate potential combos dynamically without mutating DB so dashboard reflects current inventory
        potential_candidates, warnings = _generate_recipe_combo_candidates(
            conn,
            inventory_map,
            expiry_window_days=expiry_window_days,
            max_combos_per_recipe=5,
            cannibalization_rate=0.25,
        )

        expiry_risk_products = [
            {
                "product_id": p["product_id"],
                "sku": p["sku"],
                "name": p["name"],
                "category": p["category"],
                "unit": p["unit"],
                "selling_price": p["selling_price"],
                "cost_price": p["cost_price"],
                "sellable_stock": p["sellable_stock"],
                "at_risk_quantity": p["at_risk_quantity"],
                "nearest_remaining_days": p["nearest_remaining_days"],
                "estimated_unsold_quantity": p["estimated_unsold_quantity"],
                "potential_expiry_loss": p["potential_expiry_loss"],
                "confidence_level": p["confidence_level"],
            }
            for p in inventory_map.values()
            if p["is_at_risk"]
        ]
        expiry_risk_products.sort(
            key=lambda item: (
                item["nearest_remaining_days"] if item["nearest_remaining_days"] is not None else 999,
                -item["potential_expiry_loss"],
            )
        )

        recommended_or_active = [
            c for c in combos if c["status"] in ("Recommended", "Pending Approval", "Approved", "Active")
        ]
        total_loss_avoided = round(
            sum(c["expected_loss_avoided"] for c in recommended_or_active),
            2,
        )

        return {
            "expiry_window_days": expiry_window_days,
            "allowed_windows": list(DEFAULT_ALLOWED_WINDOWS),
            "summary": {
                "expiry_risk_products_count": len(expiry_risk_products),
                "potential_recipe_combos_count": len(potential_candidates),
                "recommended_combos_count": len(recommended_or_active),
                "estimated_expiry_loss_avoided": total_loss_avoided,
                "total_recipes_count": len(recipes),
            },
            "expiry_risk_products": expiry_risk_products,
            "recipes": recipes,
            "combos": combos,
            "warnings": warnings,
        }
