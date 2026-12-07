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
