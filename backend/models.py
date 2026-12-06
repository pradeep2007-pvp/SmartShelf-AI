"""Relational table constants and ORM metadata mirroring database/schema.sql."""

CORE_TABLES: tuple[str, ...] = (
    "Users",
    "Suppliers",
    "Products",
    "Batches",
    "Sales",
    "Sale_Items",
    "Stock_Movements",
    "Alerts",
    "Marketing_Campaigns",
    "AI_Recommendations",
)
