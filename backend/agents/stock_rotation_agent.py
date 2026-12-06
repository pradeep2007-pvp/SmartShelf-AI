"""Specialized Stock Rotation Agent implementing FEFO (First Expiry, First Out) strictly for non-expired batches."""

import sqlite3
from typing import Any

from agents.base_agent import AgentMetadata, BaseSmartShelfAgent
from agents.prompts import (
    PROMPT_TEMPLATE_VERSION,
    STOCK_ROTATION_SYSTEM_PROMPT,
    build_stock_rotation_prompt,
)
from database import db_transaction
from schemas import GroqStockRotationBrief, StockRotationLogCreate
from services.groq_service import GroqService, groq_service
from utils.exceptions import AppException, NotFoundException
from utils.expiry_utils import enrich_batch_row
from utils.logging_utils import get_groq_logger

logger = get_groq_logger()


class StockRotationAgent(BaseSmartShelfAgent):
    """
    Retrieves active SQLite3 batches, sorts sellable lots strictly in FEFO order,
    identifies batches needing immediate attention, builds product-wise rotation plans,
    never recommends expired batches for sale, and persists stock rotation history.
    """

    metadata = AgentMetadata(
        name="StockRotationAgent",
        role="FEFO shelf rotation sequencing, sell-first batch selection, immediate-attention triage, and rotation history",
        version="1.0.0",
    )

    def _ensure_history_table(self, conn: sqlite3.Connection) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS Stock_Rotation_History (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                recommended_batch_id INTEGER NOT NULL,
                batch_number TEXT NOT NULL,
                remaining_quantity INTEGER NOT NULL,
                expiry_date TEXT NOT NULL,
                priority_level TEXT NOT NULL CHECK (
                    priority_level IN ('immediate_attention', 'standard_fefo')
                ),
                action_taken TEXT NOT NULL,
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (product_id) REFERENCES Products(id) ON DELETE CASCADE,
                FOREIGN KEY (recommended_batch_id) REFERENCES Batches(id) ON DELETE CASCADE
            );
            """
        )

    def _build_fefo_plan(self, conn: sqlite3.Connection) -> dict[str, Any]:
        self._ensure_history_table(conn)

        rows = conn.execute(
            """
            SELECT b.*,
                   p.name AS product_name,
                   p.sku AS product_sku,
                   p.category AS product_category,
                   p.aisle AS aisle
            FROM Batches b
            JOIN Products p ON p.id = b.product_id
            WHERE b.quantity > 0
            ORDER BY b.expiry_date ASC, b.id ASC;
            """
        ).fetchall()

        enriched_all = [enrich_batch_row(row) for row in rows]

        # Strictly separate sellable (non-expired) vs expired quarantine batches
        sellable_batches = [b for b in enriched_all if b["sell_allowed"]]
        expired_batches = [b for b in enriched_all if not b["sell_allowed"]]

        # FEFO queue: sorted by earliest expiry_date ascending, then id ascending
        sellable_batches.sort(key=lambda b: (b["expiry_date"], int(b["id"])))

        fefo_queue: list[dict[str, Any]] = []
        immediate_attention_batches: list[dict[str, Any]] = []

        for rank, b in enumerate(sellable_batches, start=1):
            is_immediate = b["expiry_risk"] in ("critical", "high")
            item = {
                "fefo_rank": rank,
                "batch_id": b["id"],
                "batch_number": b["batch_number"],
                "product_id": b["product_id"],
                "product_sku": b["product_sku"],
                "product_name": b["product_name"],
                "category": b.get("product_category", ""),
                "aisle": b.get("aisle", "Unassigned"),
                "quantity": int(b["quantity"]),
                "remaining_quantity": int(b["quantity"]),
                "manufacturing_date": b["manufacturing_date"],
                "expiry_date": b["expiry_date"],
                "remaining_days": int(b["remaining_days"]),
                "expiry_risk": b["expiry_risk"],
                "sell_allowed": True,
                "immediate_attention": is_immediate,
                "rotation_instruction": (
                    f"SELL IMMEDIATELY (FEFO #{rank}): Front-face {b['batch_number']} ({b['quantity']} units, {b['remaining_days']}d left)."
                    if is_immediate
                    else f"FEFO Queue #{rank}: Sell {b['batch_number']} ({b['quantity']} units, {b['remaining_days']}d left) before later lots."
                ),
            }
            fefo_queue.append(item)
            if is_immediate:
                immediate_attention_batches.append(item)

        quarantine_batches = [
            {
                "batch_id": b["id"],
                "batch_number": b["batch_number"],
                "product_id": b["product_id"],
                "product_sku": b["product_sku"],
                "product_name": b["product_name"],
                "aisle": b.get("aisle", "Unassigned"),
                "quantity": int(b["quantity"]),
                "expiry_date": b["expiry_date"],
                "remaining_days": int(b["remaining_days"]),
                "expiry_risk": "expired",
                "sell_allowed": False,
                "compliance_action": "DO NOT SELL — Quarantine & remove expired stock immediately.",
            }
            for b in expired_batches
        ]

        # Build product-wise rotation recommendations
        grouped_sellable: dict[int, list[dict[str, Any]]] = {}
        grouped_expired: dict[int, list[dict[str, Any]]] = {}
        product_meta: dict[int, dict[str, Any]] = {}

        for item in fefo_queue:
            pid = int(item["product_id"])
            grouped_sellable.setdefault(pid, []).append(item)
            product_meta[pid] = {
                "product_id": pid,
                "product_sku": item["product_sku"],
                "product_name": item["product_name"],
                "category": item["category"],
                "aisle": item["aisle"],
            }

        for q in quarantine_batches:
            pid = int(q["product_id"])
            grouped_expired.setdefault(pid, []).append(q)
            if pid not in product_meta:
                product_meta[pid] = {
                    "product_id": pid,
                    "product_sku": q["product_sku"],
                    "product_name": q["product_name"],
                    "category": "",
                    "aisle": q["aisle"],
                }

        product_rotations: list[dict[str, Any]] = []
        for pid, meta in product_meta.items():
            valid_lots = grouped_sellable.get(pid, [])
            exp_lots = grouped_expired.get(pid, [])
            sell_first = valid_lots[0] if valid_lots else None
            follow_up_lots = valid_lots[1:] if len(valid_lots) > 1 else []

            total_sellable_qty = sum(l["remaining_quantity"] for l in valid_lots)
            total_expired_qty = sum(l["quantity"] for l in exp_lots)
            immediate_cnt = sum(1 for l in valid_lots if l["immediate_attention"])

            if sell_first and follow_up_lots:
                next_lot = follow_up_lots[0]
                recommendation = (
                    f"Sell Batch {sell_first['batch_number']} first ({sell_first['remaining_quantity']} units, "
                    f"exp {sell_first['expiry_date']} / {sell_first['remaining_days']}d left) before "
                    f"Batch {next_lot['batch_number']} ({next_lot['expiry_date']})."
                )
            elif sell_first:
                recommendation = (
                    f"Sell Batch {sell_first['batch_number']} ({sell_first['remaining_quantity']} units, "
                    f"exp {sell_first['expiry_date']} / {sell_first['remaining_days']}d left)."
                )
            else:
                recommendation = (
                    "No sellable batches available — quarantine expired inventory immediately (Do Not Sell)."
                )

            product_rotations.append(
                {
                    **meta,
                    "sellable_batch_count": len(valid_lots),
                    "expired_batch_count": len(exp_lots),
                    "total_sellable_quantity": total_sellable_qty,
                    "total_expired_quantity": total_expired_qty,
                    "immediate_attention_count": immediate_cnt,
                    "sell_first_batch": sell_first,
                    "rotation_sequence": valid_lots,
                    "expired_quarantine_batches": exp_lots,
                    "recommendation": recommendation,
                }
            )

        # Prioritize products with immediate attention or earliest expiry first
        product_rotations.sort(
            key=lambda p: (
                0 if p["immediate_attention_count"] > 0 else 1,
                p["sell_first_batch"]["remaining_days"] if p["sell_first_batch"] else 9999,
                p["product_name"],
            )
        )

        # Rotation history from Stock_Rotation_History
        hist_rows = conn.execute(
            """
            SELECT h.*, p.name AS product_name, p.sku AS product_sku
            FROM Stock_Rotation_History h
            JOIN Products p ON p.id = h.product_id
            ORDER BY h.id DESC
            LIMIT 30;
            """
        ).fetchall()

        # Also include recent FEFO sales batch allocations as operational rotation evidence
        sales_hist_rows = conn.execute(
            """
            SELECT si.id AS sale_item_id, s.invoice_number, s.sold_at, s.channel,
                   p.id AS product_id, p.sku AS product_sku, p.name AS product_name,
                   b.id AS batch_id, b.batch_number, b.expiry_date,
                   si.quantity AS quantity_sold
            FROM Sale_Items si
            JOIN Sales s ON s.id = si.sale_id
            JOIN Products p ON p.id = si.product_id
            LEFT JOIN Batches b ON b.id = si.batch_id
            ORDER BY si.id DESC
            LIMIT 20;
            """
        ).fetchall()

        summary = {
            "total_active_batches": len(enriched_all),
            "sellable_batches_count": len(fefo_queue),
            "expired_excluded_count": len(quarantine_batches),
            "immediate_attention_count": len(immediate_attention_batches),
            "products_with_sellable_stock": sum(1 for p in product_rotations if p["sell_first_batch"]),
            "multi_batch_products_count": sum(1 for p in product_rotations if p["sellable_batch_count"] > 1),
        }

        return {
            "summary": summary,
            "fefo_queue": fefo_queue,
            "immediate_attention_batches": immediate_attention_batches,
            "quarantine_batches": quarantine_batches,
            "product_rotations": product_rotations,
            "rotation_history": [dict(r) for r in hist_rows],
            "fefo_sales_history": [dict(r) for r in sales_hist_rows],
        }

    def record_rotation_action(self, payload: StockRotationLogCreate) -> dict[str, Any]:
        """Records a FEFO shelf rotation action in Stock_Rotation_History; blocks expired batches from sale rotation."""
        with db_transaction() as conn:
            self._ensure_history_table(conn)

            row = conn.execute(
                """
                SELECT b.*, p.name AS product_name, p.sku AS product_sku, p.category AS product_category
                FROM Batches b
                JOIN Products p ON p.id = b.product_id
                WHERE b.id = ? AND b.product_id = ?;
                """,
                (payload.batch_id, payload.product_id),
            ).fetchone()
            if not row:
                raise NotFoundException(
                    f"Batch {payload.batch_id} for product {payload.product_id} not found."
                )

            batch = enrich_batch_row(row)
            if not batch["sell_allowed"]:
                raise AppException(
                    message=(
                        f"Expired batch {batch['batch_number']} cannot be rotated for sale. "
                        "Quarantine and dispose instead."
                    ),
                    status_code=400,
                    code="EXPIRED_BATCH_ROTATION_BLOCKED",
                )

            priority = (
                "immediate_attention"
                if batch["expiry_risk"] in ("critical", "high")
                else "standard_fefo"
            )
            cursor = conn.execute(
                """
                INSERT INTO Stock_Rotation_History (
                    product_id, recommended_batch_id, batch_number,
                    remaining_quantity, expiry_date, priority_level,
                    action_taken, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    payload.product_id,
                    payload.batch_id,
                    batch["batch_number"],
                    int(batch["quantity"]),
                    batch["expiry_date"],
                    priority,
                    payload.action_taken,
                    payload.notes.strip() if payload.notes else None,
                ),
            )
            created = conn.execute(
                """
                SELECT h.*, p.name AS product_name, p.sku AS product_sku
                FROM Stock_Rotation_History h
                JOIN Products p ON p.id = h.product_id
                WHERE h.id = ?;
                """,
                (cursor.lastrowid,),
            ).fetchone()
            return dict(created)

    def run(
        self,
        *,
        include_ai_explanation: bool = False,
        llm: GroqService | None = None,
    ) -> dict[str, Any]:
        """Executes FEFO Stock Rotation Agent against SQLite3 and optionally enriches with Groq guidance."""
        with db_transaction() as conn:
            plan = self._build_fefo_plan(conn)

        s = plan["summary"]
        fallback_exec = (
            f"FEFO queue active across {s['sellable_batches_count']} sellable batch(es); "
            f"{s['immediate_attention_count']} require immediate attention and "
            f"{s['expired_excluded_count']} expired lot(s) are excluded from sale."
            if s["total_active_batches"] > 0
            else "No active batches in inventory yet."
        )
        fallback_expl = (
            "Batches are ordered strictly by earliest expiry date (First Expiry, First Out). "
            "Expired batches are quarantined and never recommended for sale."
        )
        narrative = {
            "executive_summary": fallback_exec,
            "explanation": fallback_expl,
            "floor_priorities": [
                item["rotation_instruction"]
                for item in plan["immediate_attention_batches"][:3]
            ],
            "explanation_source": "python_rules",
        }
        groq_meta = None

        if include_ai_explanation and s["total_active_batches"] > 0:
            ai_client = llm or groq_service
            try:
                user_prompt = build_stock_rotation_prompt(plan)
                parsed, groq_meta = ai_client.generate_structured_json(
                    system_prompt=STOCK_ROTATION_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                    response_model=GroqStockRotationBrief,
                    task_name="stock_rotation_agent",
                )
                narrative = {
                    "executive_summary": parsed.executive_summary,
                    "explanation": parsed.explanation,
                    "floor_priorities": parsed.floor_priorities,
                    "explanation_source": "groq",
                }
            except AppException as exc:
                logger.warning(
                    "StockRotationAgent falling back to Python rules due to %s",
                    exc.code,
                )

        return {
            "agent": self.describe(),
            "prompt_version": PROMPT_TEMPLATE_VERSION,
            **plan,
            **narrative,
            "groq_meta": groq_meta,
        }


stock_rotation_agent = StockRotationAgent()
