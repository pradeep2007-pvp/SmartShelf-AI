"""Pure Python batch expiry day calculation, 5-tier risk classification, and safe guidance."""

from datetime import date
import sqlite3
from typing import Any


def calculate_remaining_days(expiry_date_str: str, reference_date: date | None = None) -> int:
    """Computes whole days remaining until expiry_date (negative if already expired)."""
    ref = reference_date or date.today()
    return (date.fromisoformat(expiry_date_str) - ref).days


def classify_expiry_risk(remaining_days: int) -> tuple[str, bool]:
    """
    Maps remaining days to 5-tier risk category and sell_allowed compliance flag:
    - Expired: negative days (< 0)
    - Critical: 0-2 days
    - High: 3-7 days
    - Medium: 8-15 days
    - Safe: > 15 days
    """
    if remaining_days < 0:
        return "expired", False
    if remaining_days <= 2:
        return "critical", True
    if remaining_days <= 7:
        return "high", True
    if remaining_days <= 15:
        return "medium", True
    return "safe", True


def get_expiry_guidance(expiry_risk: str) -> str:
    """
    Returns safe operational recommendation for a risk tier.
    Never recommends selling or discounting expired products.
    """
    if expiry_risk == "expired":
        return "Do Not Sell — Quarantine and remove expired batch from shelf immediately."
    if expiry_risk == "critical":
        return "Prioritize immediate FEFO clearance or safe flash markdown before expiry."
    if expiry_risk == "high":
        return "Move forward in FEFO rotation and schedule targeted promotion."
    if expiry_risk == "medium":
        return "Monitor sell-through velocity ahead of the 7-day risk window."
    return "Healthy shelf life — maintain standard shelf placement."


def enrich_batch_row(
    row: sqlite3.Row,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Converts a batch SQLite row to dict and attaches remaining_days, risk, sell_allowed, and guidance."""
    item = dict(row)
    remaining_days = calculate_remaining_days(item["expiry_date"], reference_date=reference_date)
    risk, sell_allowed = classify_expiry_risk(remaining_days)
    item["remaining_days"] = remaining_days
    item["expiry_risk"] = risk
    item["sell_allowed"] = sell_allowed
    item["recommended_action"] = get_expiry_guidance(risk)
    return item
