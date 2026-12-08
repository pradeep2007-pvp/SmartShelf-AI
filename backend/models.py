"""SQLAlchemy 2.0 ORM models mirroring SmartShelf AI's relational SQLite3 schema."""

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base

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


class User(Base):
    """Registered user account supporting salted PBKDF2 email auth or verified Google OAuth."""

    __tablename__ = "Users"
    __table_args__ = (
        CheckConstraint("length(trim(name)) >= 2", name="ck_users_name_len"),
        CheckConstraint("auth_provider IN ('email', 'google')", name="ck_users_provider"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    auth_provider: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'email'")
    )
    role: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'manager'")
    )
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    sales: Mapped[list["Sale"]] = relationship("Sale", back_populates="user")
    stock_movements: Mapped[list["StockMovement"]] = relationship(
        "StockMovement", back_populates="user"
    )


class Supplier(Base):
    """Product vendor / wholesale cold-chain supplier."""

    __tablename__ = "Suppliers"
    __table_args__ = (
        CheckConstraint("length(trim(name)) >= 2", name="ck_suppliers_name_len"),
        CheckConstraint("lead_time_days >= 0", name="ck_suppliers_lead_time"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    contact_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    email: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str | None] = mapped_column(Text, nullable=True)
    lead_time_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("3")
    )
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    products: Mapped[list["Product"]] = relationship(
        "Product", back_populates="supplier"
    )
    batches: Mapped[list["Batch"]] = relationship("Batch", back_populates="supplier")


class Product(Base):
    """Store SKU catalog record with pricing, aisle placement, and low-stock threshold."""

    __tablename__ = "Products"
    __table_args__ = (
        CheckConstraint("length(trim(name)) >= 2", name="ck_products_name_len"),
        CheckConstraint("length(trim(category)) >= 1", name="ck_products_category_len"),
        CheckConstraint("purchase_cost > 0", name="ck_products_purchase_cost"),
        CheckConstraint("selling_price > 0", name="ck_products_selling_price"),
        CheckConstraint("low_stock_threshold >= 0", name="ck_products_low_stock"),
        Index("idx_products_category", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    barcode: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'Units'")
    )
    description: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    aisle: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'Unassigned'")
    )
    supplier_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Suppliers.id", ondelete="SET NULL"), nullable=True
    )
    purchase_cost: Mapped[float] = mapped_column(Float, nullable=False)
    selling_price: Mapped[float] = mapped_column(Float, nullable=False)
    low_stock_threshold: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("15")
    )
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    supplier: Mapped["Supplier | None"] = relationship(
        "Supplier", back_populates="products"
    )
    batches: Mapped[list["Batch"]] = relationship(
        "Batch", back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )
    alerts: Mapped[list["Alert"]] = relationship(
        "Alert", back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )
    stock_movements: Mapped[list["StockMovement"]] = relationship(
        "StockMovement",
        back_populates="product",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    ai_recommendations: Mapped[list["AIRecommendation"]] = relationship(
        "AIRecommendation",
        back_populates="product",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    rotation_history: Mapped[list["StockRotationHistory"]] = relationship(
        "StockRotationHistory",
        back_populates="product",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Batch(Base):
    """Per-lot inventory batch tracking manufacturing date, expiry date, and FEFO stock."""

    __tablename__ = "Batches"
    __table_args__ = (
        CheckConstraint("quantity >= 0", name="ck_batches_non_negative_qty"),
        CheckConstraint("purchase_cost > 0", name="ck_batches_purchase_cost"),
        CheckConstraint("expiry_date > manufacturing_date", name="ck_batches_dates"),
        Index("idx_batches_product_expiry", "product_id", "expiry_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="CASCADE"), nullable=False
    )
    supplier_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Suppliers.id", ondelete="SET NULL"), nullable=True
    )
    manufacturing_date: Mapped[str] = mapped_column(Text, nullable=False)
    expiry_date: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    purchase_cost: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    product: Mapped["Product"] = relationship("Product", back_populates="batches")
    supplier: Mapped["Supplier | None"] = relationship(
        "Supplier", back_populates="batches"
    )
    alerts: Mapped[list["Alert"]] = relationship(
        "Alert", back_populates="batch", cascade="all, delete-orphan", passive_deletes=True
    )


class Sale(Base):
    """POS invoice header summarizing total revenue and cost."""

    __tablename__ = "Sales"
    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="ck_sales_total_amount"),
        CheckConstraint("total_cost >= 0", name="ck_sales_total_cost"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_number: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Users.id", ondelete="SET NULL"), nullable=True
    )
    channel: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'In-Store POS'")
    )
    total_amount: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    total_cost: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    sold_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    user: Mapped["User | None"] = relationship("User", back_populates="sales")
    items: Mapped[list["SaleItem"]] = relationship(
        "SaleItem", back_populates="sale", cascade="all, delete-orphan", passive_deletes=True
    )


class SaleItem(Base):
    """FEFO batch-allocated line item belonging to a Sale invoice."""

    __tablename__ = "Sale_Items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_sale_items_qty"),
        CheckConstraint("unit_price > 0", name="ck_sale_items_unit_price"),
        CheckConstraint("purchase_cost >= 0", name="ck_sale_items_cost"),
        CheckConstraint("line_total >= 0", name="ck_sale_items_line_total"),
        Index("idx_sale_items_sale", "sale_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sale_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Sales.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="RESTRICT"), nullable=False
    )
    batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Batches.id", ondelete="SET NULL"), nullable=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    purchase_cost: Mapped[float] = mapped_column(Float, nullable=False)
    line_total: Mapped[float] = mapped_column(Float, nullable=False)

    sale: Mapped["Sale"] = relationship("Sale", back_populates="items")


class StockMovement(Base):
    """Audit ledger entry for stock-in, stock-out, adjustments, and expired disposals."""

    __tablename__ = "Stock_Movements"
    __table_args__ = (
        CheckConstraint(
            "movement_type IN ('IN', 'OUT', 'ADJUSTMENT', 'QUARANTINE', 'EXPIRED_DISPOSAL')",
            name="ck_stock_movements_type",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="CASCADE"), nullable=False
    )
    batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Batches.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Users.id", ondelete="SET NULL"), nullable=True
    )
    movement_type: Mapped[str] = mapped_column(Text, nullable=False)
    quantity_change: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    product: Mapped["Product"] = relationship("Product", back_populates="stock_movements")
    user: Mapped["User | None"] = relationship("User", back_populates="stock_movements")


class Alert(Base):
    """Deduplicated expiry or low-stock alert record."""

    __tablename__ = "Alerts"
    __table_args__ = (
        CheckConstraint(
            "category IN ('expired', 'critical_expiry', 'high_risk', 'low_stock')",
            name="ck_alerts_category",
        ),
        CheckConstraint(
            "severity IN ('red', 'critical', 'orange', 'yellow', 'green')",
            name="ck_alerts_severity",
        ),
        CheckConstraint("is_read IN (0, 1)", name="ck_alerts_is_read"),
        CheckConstraint("archived IN (0, 1)", name="ck_alerts_archived"),
        Index("idx_alerts_category_read", "category", "is_read"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="CASCADE"), nullable=False
    )
    batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Batches.id", ondelete="CASCADE"), nullable=True
    )
    category: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    archived: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    product: Mapped["Product"] = relationship("Product", back_populates="alerts")
    batch: Mapped["Batch | None"] = relationship("Batch", back_populates="alerts")


class MarketingCampaign(Base):
    """Promotional / bundle draft campaign requiring owner or manager approval."""

    __tablename__ = "Marketing_Campaigns"
    __table_args__ = (
        CheckConstraint("length(trim(title)) >= 2", name="ck_campaigns_title_len"),
        CheckConstraint(
            "discount_pct >= 0 AND discount_pct <= 100", name="ck_campaigns_discount"
        ),
        CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected')",
            name="ck_campaigns_approval",
        ),
        CheckConstraint(
            "campaign_status IN ('draft', 'active', 'paused', 'completed')",
            name="ck_campaigns_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    target_product_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="SET NULL"), nullable=True
    )
    related_product_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="SET NULL"), nullable=True
    )
    discount_pct: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    expected_uplift: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    campaign_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'draft'")
    )
    approved_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )


class AIRecommendation(Base):
    """Advisory recommendation persisted for shop-owner review."""

    __tablename__ = "AI_Recommendations"
    __table_args__ = (
        CheckConstraint(
            "discount_pct >= 0 AND discount_pct <= 100", name="ck_ai_rec_discount"
        ),
        CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1",
            name="ck_ai_rec_confidence",
        ),
        CheckConstraint(
            "approval_status IN ('pending', 'approved', 'rejected')",
            name="ck_ai_rec_approval",
        ),
        Index("idx_ai_rec_status", "approval_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="CASCADE"), nullable=False
    )
    batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Batches.id", ondelete="SET NULL"), nullable=True
    )
    recommendation_type: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    discount_pct: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    confidence_score: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0.85")
    )
    projected_impact: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    approved_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    product: Mapped["Product"] = relationship(
        "Product", back_populates="ai_recommendations"
    )
    prevention_item: Mapped["PreventionStrategyItem | None"] = relationship(
        "PreventionStrategyItem",
        back_populates="recommendation",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class DailyInventorySummary(Base):
    """Daily rollup generated by AlertAgent."""

    __tablename__ = "Daily_Inventory_Summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    summary_date: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    total_products: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_batches: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_sellable_units: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_expired_units: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    expired_alerts_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    critical_alerts_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    high_risk_alerts_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    low_stock_alerts_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    active_alerts_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )
    updated_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )


class StockRotationHistory(Base):
    """Audit log of FEFO shelf rotation actions."""

    __tablename__ = "Stock_Rotation_History"
    __table_args__ = (
        CheckConstraint(
            "priority_level IN ('immediate_attention', 'standard_fefo')",
            name="ck_rotation_priority",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="CASCADE"), nullable=False
    )
    recommended_batch_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Batches.id", ondelete="CASCADE"), nullable=False
    )
    batch_number: Mapped[str] = mapped_column(Text, nullable=False)
    remaining_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    expiry_date: Mapped[str] = mapped_column(Text, nullable=False)
    priority_level: Mapped[str] = mapped_column(Text, nullable=False)
    action_taken: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    product: Mapped["Product"] = relationship("Product", back_populates="rotation_history")


class PreventionStrategyItem(Base):
    """Deduplicated 8-strategy prevention recommendation metadata."""

    __tablename__ = "Prevention_Strategy_Items"
    __table_args__ = (
        CheckConstraint(
            "strategy_key IN ("
            "'fefo_rotation', 'smart_discount', 'combo_offer', 'demand_forecast', "
            "'stock_redistribution', 'smart_purchasing', 'shelf_priority', 'wastage_analysis'"
            ")",
            name="ck_prevention_strategy_key",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recommendation_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("AI_Recommendations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    dedup_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    strategy_key: Mapped[str] = mapped_column(Text, nullable=False)
    risk_level: Mapped[str] = mapped_column(Text, nullable=False)
    problem_identified: Mapped[str] = mapped_column(Text, nullable=False)
    expected_benefit: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_financial_impact: Mapped[str] = mapped_column(Text, nullable=False)

    recommendation: Mapped["AIRecommendation"] = relationship(
        "AIRecommendation", back_populates="prevention_item"
    )


class SemanticVectorLink(Base):
    """Links ChromaDB / FAISS vector IDs cleanly back to live SQLite3 rows."""

    __tablename__ = "Semantic_Vector_Links"
    __table_args__ = (
        CheckConstraint(
            "source_table IN ("
            "'Products', 'Sales', 'Daily_Inventory_Summaries', "
            "'Marketing_Campaigns', 'AI_Recommendations'"
            ")",
            name="ck_semantic_source_table",
        ),
        UniqueConstraint("source_table", "source_id", name="uq_semantic_source"),
        Index("idx_semantic_links_source", "source_table", "source_id"),
    )

    vector_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_table: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_model: Mapped[str] = mapped_column(Text, nullable=False)
    indexed_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )


class WorkflowExecutionLog(Base):
    """End-to-end execution trace for coordinated multi-agent runs."""

    __tablename__ = "Workflow_Execution_Logs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'completed', 'completed_with_warnings', 'failed')",
            name="ck_workflow_exec_status",
        ),
        CheckConstraint("include_ai IN (0, 1)", name="ck_workflow_include_ai"),
        CheckConstraint(
            "create_draft_campaigns IN (0, 1)", name="ck_workflow_draft_campaigns"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_uuid: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    trigger: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'manual'")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    include_ai: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    create_draft_campaigns: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    total_duration_ms: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    stages_completed: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    stages_failed: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    summary_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'{}'")
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )
    completed_at: Mapped[str | None] = mapped_column(Text, nullable=True)

    stages: Mapped[list["WorkflowStageLog"]] = relationship(
        "WorkflowStageLog",
        back_populates="workflow_run",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class WorkflowStageLog(Base):
    """Per-agent stage metrics and status inside a WorkflowExecutionLog."""

    __tablename__ = "Workflow_Stage_Logs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'degraded', 'failed', 'skipped')",
            name="ck_workflow_stage_status",
        ),
        Index("idx_workflow_stages_run", "workflow_run_id", "step_order"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Workflow_Execution_Logs.id", ondelete="CASCADE"), nullable=False
    )
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_key: Mapped[str] = mapped_column(Text, nullable=False)
    agent_name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    duration_ms: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    metrics_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'{}'")
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    workflow_run: Mapped["WorkflowExecutionLog"] = relationship(
        "WorkflowExecutionLog", back_populates="stages"
    )


class Recipe(Base):
    """Database-backed recipe blueprint referencing store Products."""

    __tablename__ = "Recipes"
    __table_args__ = (
        CheckConstraint("length(trim(name)) >= 2", name="ck_recipes_name_len"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    preparation_instructions: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )
    updated_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    ingredients: Mapped[list["RecipeIngredient"]] = relationship(
        "RecipeIngredient",
        back_populates="recipe",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    combos: Mapped[list["RecipeCombo"]] = relationship(
        "RecipeCombo",
        back_populates="recipe",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RecipeIngredient(Base):
    """Ingredient requirement linking a Recipe to a Product."""

    __tablename__ = "Recipe_Ingredients"
    __table_args__ = (
        CheckConstraint("required_quantity > 0", name="ck_recipe_ing_qty"),
        CheckConstraint("is_optional IN (0, 1)", name="ck_recipe_ing_optional"),
        UniqueConstraint("recipe_id", "product_id", name="uq_recipe_ingredient"),
        Index("idx_recipe_ingredients_recipe", "recipe_id"),
        Index("idx_recipe_ingredients_product", "product_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recipe_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Recipes.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="CASCADE"), nullable=False
    )
    required_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'units'"))
    is_optional: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )

    recipe: Mapped["Recipe"] = relationship("Recipe", back_populates="ingredients")
    product: Mapped["Product"] = relationship("Product")
    alternatives: Mapped[list["RecipeIngredientAlternative"]] = relationship(
        "RecipeIngredientAlternative",
        back_populates="recipe_ingredient",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RecipeIngredientAlternative(Base):
    """Approved substitute Product for a RecipeIngredient."""

    __tablename__ = "Recipe_Ingredient_Alternatives"
    __table_args__ = (
        CheckConstraint("approved IN (0, 1)", name="ck_recipe_alt_approved"),
        UniqueConstraint(
            "recipe_ingredient_id",
            "alternative_product_id",
            name="uq_recipe_ing_alt",
        ),
        Index("idx_recipe_alts_ingredient", "recipe_ingredient_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recipe_ingredient_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Recipe_Ingredients.id", ondelete="CASCADE"), nullable=False
    )
    alternative_product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="CASCADE"), nullable=False
    )
    approved: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )

    recipe_ingredient: Mapped["RecipeIngredient"] = relationship(
        "RecipeIngredient", back_populates="alternatives"
    )
    alternative_product: Mapped["Product"] = relationship("Product")


class RecipeCombo(Base):
    """Optimized expiry-based recipe combo recommendation & approval lifecycle."""

    __tablename__ = "Recipe_Combos"
    __table_args__ = (
        CheckConstraint("total_cost >= 0", name="ck_recipe_combo_cost"),
        CheckConstraint("normal_price >= 0", name="ck_recipe_combo_normal"),
        CheckConstraint("suggested_price >= 0", name="ck_recipe_combo_suggested"),
        CheckConstraint(
            "discount_percentage >= 0 AND discount_percentage <= 100",
            name="ck_recipe_combo_discount",
        ),
        CheckConstraint("expected_combo_demand >= 0", name="ck_recipe_combo_demand"),
        CheckConstraint(
            "confidence_level IN ('high', 'medium', 'low')",
            name="ck_recipe_combo_confidence",
        ),
        CheckConstraint(
            "status IN ('Recommended', 'Pending Approval', 'Approved', 'Active', 'Rejected', 'Expired')",
            name="ck_recipe_combo_status",
        ),
        Index("idx_recipe_combos_recipe", "recipe_id"),
        Index("idx_recipe_combos_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recipe_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Recipes.id", ondelete="CASCADE"), nullable=False
    )
    combo_name: Mapped[str] = mapped_column(Text, nullable=False)
    total_cost: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    normal_price: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    suggested_price: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    discount_percentage: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    expected_combo_demand: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    expected_revenue: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    expected_profit: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    expected_loss_avoided: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    expected_unsold_quantity: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    baseline_outcome: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    combo_outcome: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    incremental_benefit: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    confidence_level: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'low'")
    )
    recommendation_reason: Mapped[str] = mapped_column(Text, nullable=False)
    ai_explanation: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'Recommended'")
    )
    approved_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )
    updated_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    recipe: Mapped["Recipe"] = relationship("Recipe", back_populates="combos")
    items: Mapped[list["RecipeComboItem"]] = relationship(
        "RecipeComboItem",
        back_populates="combo",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RecipeComboItem(Base):
    """Specific batch-allocated product included inside a RecipeCombo."""

    __tablename__ = "Recipe_Combo_Items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_recipe_combo_item_qty"),
        CheckConstraint("unit_cost >= 0", name="ck_recipe_combo_item_cost"),
        CheckConstraint("selling_price >= 0", name="ck_recipe_combo_item_price"),
        CheckConstraint("is_at_risk IN (0, 1)", name="ck_recipe_combo_item_risk"),
        Index("idx_recipe_combo_items_combo", "combo_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    combo_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Recipe_Combos.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="CASCADE"), nullable=False
    )
    batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Batches.id", ondelete="SET NULL"), nullable=True
    )
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    unit_cost: Mapped[float] = mapped_column(Float, nullable=False)
    selling_price: Mapped[float] = mapped_column(Float, nullable=False)
    expiry_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_at_risk: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )

    combo: Mapped["RecipeCombo"] = relationship("RecipeCombo", back_populates="items")
    product: Mapped["Product"] = relationship("Product")
    batch: Mapped["Batch | None"] = relationship("Batch")


# ==============================================================================
# ML-Based Universal Document Learning & Product Import Models
# ==============================================================================


class MLModelVersion(Base):
    """Tracks incremental ML field-mapping classifier versions and real validation accuracy."""

    __tablename__ = "ML_Model_Versions"
    __table_args__ = (
        CheckConstraint("training_examples_count >= 0", name="ck_ml_model_train_cnt"),
        CheckConstraint("verified_examples_count >= 0", name="ck_ml_model_ver_cnt"),
        CheckConstraint("is_active IN (0, 1)", name="ck_ml_model_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_tag: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    algorithm: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'hybrid-sbert-tfidf-sgd'")
    )
    training_examples_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    verified_examples_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    validation_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_active: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    notes: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    trained_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )


class DocumentImportJob(Base):
    """Tracks each uploaded document, format classification, extraction stage, and counts."""

    __tablename__ = "Document_Import_Jobs"
    __table_args__ = (
        CheckConstraint("file_size_bytes >= 0", name="ck_doc_job_size"),
        CheckConstraint("used_ocr IN (0, 1)", name="ck_doc_job_ocr"),
        CheckConstraint(
            "processing_status IN ('processing', 'awaiting_confirmation', 'partially_imported', 'imported', 'failed')",
            name="ck_doc_job_status",
        ),
        Index("idx_doc_import_jobs_status", "processing_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    file_extension: Mapped[str] = mapped_column(Text, nullable=False)
    detected_format: Mapped[str] = mapped_column(Text, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    file_sha256: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    extraction_engine: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    used_ocr: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    processing_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'awaiting_confirmation'")
    )
    processing_stages_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'[]'")
    )
    detected_columns_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'[]'")
    )
    field_mappings_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'[]'")
    )
    total_rows_extracted: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    valid_rows_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    invalid_rows_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    imported_rows_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    rejected_rows_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    model_version: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'v1.0-base'")
    )
    error_message: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    uploaded_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )
    updated_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    rows: Mapped[list["ProductImportRow"]] = relationship(
        "ProductImportRow",
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class DocumentFieldMapping(Base):
    """Verified & evaluated field-mapping training examples separate from inventory tables."""

    __tablename__ = "Document_Field_Mappings"
    __table_args__ = (
        CheckConstraint(
            "confidence_score >= 0.0 AND confidence_score <= 1.0",
            name="ck_doc_map_conf",
        ),
        CheckConstraint(
            "confidence_tier IN ('high', 'medium', 'low')",
            name="ck_doc_map_tier",
        ),
        CheckConstraint("was_corrected IN (0, 1)", name="ck_doc_map_corrected"),
        CheckConstraint("verified_by_manager IN (0, 1)", name="ck_doc_map_verified"),
        Index("idx_doc_mappings_verified", "verified_by_manager", "normalized_column"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Document_Import_Jobs.id", ondelete="SET NULL"), nullable=True
    )
    source_column: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_column: Mapped[str] = mapped_column(Text, nullable=False)
    predicted_field: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'ignore'")
    )
    target_field: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0.0")
    )
    confidence_tier: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'low'")
    )
    sample_values_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'[]'")
    )
    was_corrected: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    verified_by_manager: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    model_version: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'v1.0-base'")
    )
    verified_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )


class ProductImportRow(Base):
    """Per-job staging/audit row preserving original values, mapping confidences, and validation."""

    __tablename__ = "Product_Import_Rows"
    __table_args__ = (
        CheckConstraint("row_index >= 0", name="ck_import_row_idx"),
        CheckConstraint("is_duplicate IN (0, 1)", name="ck_import_row_dup"),
        CheckConstraint(
            "row_status IN ('pending', 'valid', 'invalid', 'imported', 'rejected', 'removed')",
            name="ck_import_row_status",
        ),
        Index("idx_import_rows_job", "job_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("Document_Import_Jobs.id", ondelete="CASCADE"), nullable=False
    )
    row_index: Mapped[int] = mapped_column(Integer, nullable=False)
    original_row_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'{}'")
    )
    mapped_fields_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'{}'")
    )
    field_confidences_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'{}'")
    )
    validation_errors_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'[]'")
    )
    is_duplicate: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    duplicate_reason: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    row_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    imported_product_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Products.id", ondelete="SET NULL"), nullable=True
    )
    imported_batch_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Batches.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )
    updated_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    job: Mapped["DocumentImportJob"] = relationship(
        "DocumentImportJob", back_populates="rows"
    )
    imported_product: Mapped["Product | None"] = relationship("Product")
    imported_batch: Mapped["Batch | None"] = relationship("Batch")


# ==============================================================================
# Asynchronous Background Workflow Job Models
# ==============================================================================


class WorkflowJob(Base):
    """Persisted background job record tracking async 10-stage Coordinated AI runs."""

    __tablename__ = "Workflow_Jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'partially_completed', 'failed', 'cancelled')",
            name="ck_wf_job_status",
        ),
        CheckConstraint("total_stages >= 1", name="ck_wf_job_total"),
        CheckConstraint("completed_stages >= 0", name="ck_wf_job_comp"),
        CheckConstraint("failed_stages >= 0", name="ck_wf_job_fail"),
        CheckConstraint(
            "progress_percentage >= 0 AND progress_percentage <= 100",
            name="ck_wf_job_pct",
        ),
        Index("idx_workflow_jobs_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'queued'")
    )
    trigger: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'manual'")
    )
    include_ai: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    create_draft_campaigns: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    total_stages: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("10")
    )
    completed_stages: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    failed_stages: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    current_stage: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    progress_percentage: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    params_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'{}'")
    )
    summary_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'{}'")
    )
    module_outputs_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'{}'")
    )
    workflow_run_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("Workflow_Execution_Logs.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    created_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )
    updated_at: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("(datetime('now'))")
    )

    stages: Mapped[list["WorkflowJobStage"]] = relationship(
        "WorkflowJobStage",
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class WorkflowJobStage(Base):
    """Per-stage progress and timing row for an asynchronous WorkflowJob."""

    __tablename__ = "Workflow_Job_Stages"
    __table_args__ = (
        CheckConstraint("stage_number >= 1", name="ck_wf_js_num"),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'skipped')",
            name="ck_wf_js_status",
        ),
        UniqueConstraint("job_id", "stage_number", name="uq_wf_js_job_num"),
        Index("idx_workflow_job_stages_job", "job_id", "stage_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        Text, ForeignKey("Workflow_Jobs.job_id", ondelete="CASCADE"), nullable=False
    )
    stage_number: Mapped[int] = mapped_column(Integer, nullable=False)
    stage_key: Mapped[str] = mapped_column(Text, nullable=False)
    stage_name: Mapped[str] = mapped_column(Text, nullable=False)
    agent_name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'pending'")
    )
    started_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    execution_time: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0.0")
    )
    result_summary: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )
    metrics_json: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'{}'")
    )
    error_message: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("''")
    )

    job: Mapped["WorkflowJob"] = relationship("WorkflowJob", back_populates="stages")

