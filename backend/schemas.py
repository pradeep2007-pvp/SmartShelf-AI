"""Pydantic schemas for SmartShelf AI API validation, responses, and Swagger docs."""

from datetime import date, datetime
import math
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class APIStatusResponse(BaseModel):
    """Root API metadata response."""

    name: str = Field(..., examples=["SmartShelf AI Backend"])
    version: str = Field(..., examples=["0.1.0"])
    environment: str = Field(..., examples=["development"])
    docs_url: str = Field(..., examples=["/docs"])
    health_url: str = Field(..., examples=["/health"])


class HealthResponse(BaseModel):
    """Service health-check payload."""

    status: str = Field(..., examples=["healthy"])
    service: str = Field(..., examples=["SmartShelf AI Backend"])
    version: str = Field(..., examples=["0.1.0"])
    environment: str = Field(..., examples=["development"])
    database: str = Field(..., examples=["connected"])
    database_backend: str = Field(default="sqlite", examples=["turso"])
    database_host: str = Field(default="local-sqlite", examples=["smartshelf-prod-pradeepdimmiti.aws-ap-south-1.turso.io"])
    tables_count: int = Field(default=0, examples=[16])
    database_error: str | None = Field(default=None)
    timestamp: str = Field(..., examples=["2026-12-05T15:30:00Z"])


class ErrorDetail(BaseModel):
    """Structured error information."""

    code: str = Field(..., examples=["VALIDATION_ERROR"])
    message: str = Field(..., examples=["Request validation failed."])
    details: Any = None


class ErrorResponse(BaseModel):
    """Standard error envelope returned across all exception handlers."""

    success: bool = Field(default=False)
    error: ErrorDetail


class SupplierCreate(BaseModel):
    """Validated supplier creation payload."""

    name: str = Field(..., min_length=2, max_length=120)
    contact_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=40)
    lead_time_days: int = Field(default=3, ge=0)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Supplier name must be at least 2 non-space characters.")
        return cleaned


class _ProductBase(BaseModel):
    """Shared validation rules for creating and updating products."""

    sku: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=150)
    barcode: str = Field(..., min_length=6, max_length=64)
    category: str = Field(..., min_length=1, max_length=80)
    unit: str = Field(default="Units", max_length=32)
    description: str = Field(default="", max_length=600)
    aisle: str = Field(default="Unassigned", max_length=100)
    supplier_id: int | None = Field(default=None, gt=0)
    purchase_cost: float = Field(..., gt=0)
    selling_price: float = Field(..., gt=0)
    low_stock_threshold: int = Field(default=15, ge=0)

    @field_validator("sku", "name", "barcode", "category")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned

    @field_validator("unit")
    @classmethod
    def normalize_unit(cls, value: str) -> str:
        cleaned = (value or "").strip()
        return cleaned or "Units"

    @field_validator("aisle")
    @classmethod
    def normalize_aisle(cls, value: str) -> str:
        cleaned = value.strip()
        return cleaned or "Unassigned"

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        return value.strip()

    @field_validator("name")
    @classmethod
    def validate_product_name(cls, value: str) -> str:
        if len(value.strip()) < 2:
            raise ValueError("Product name must be at least 2 characters.")
        return value.strip()

    @field_validator("barcode")
    @classmethod
    def validate_barcode(cls, value: str) -> str:
        if len(value.strip()) < 6:
            raise ValueError("Barcode must be at least 6 characters.")
        return value.strip()

    @field_validator("purchase_cost", "selling_price")
    @classmethod
    def validate_finite_price(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Price must be a finite number greater than 0.")
        return round(value, 2)


class ProductCreate(_ProductBase):
    """Validated product creation payload with optional atomic initial stock batch."""

    initial_quantity: int = Field(default=0, ge=0)
    expiry_date: date | None = Field(default=None)
    manufacturing_date: date | None = Field(default=None)
    supplier_name: str | None = Field(default=None, max_length=120)
    batch_number: str | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def validate_initial_stock_dates(self) -> "ProductCreate":
        if self.initial_quantity > 0 and self.expiry_date is None:
            raise ValueError(
                "expiry_date is required when initial_quantity is greater than 0."
            )
        if (
            self.manufacturing_date is not None
            and self.expiry_date is not None
            and self.expiry_date <= self.manufacturing_date
        ):
            raise ValueError("expiry_date must be after manufacturing_date.")
        return self


class ProductUpdate(_ProductBase):
    """Validated product update payload."""


class _BatchBase(BaseModel):
    """Shared validation rules for creating and updating batches."""

    batch_number: str = Field(..., min_length=3, max_length=64)
    product_id: int = Field(..., gt=0)
    supplier_id: int | None = Field(default=None, gt=0)
    manufacturing_date: date
    expiry_date: date
    quantity: int = Field(..., ge=0)
    purchase_cost: float = Field(..., gt=0)

    @field_validator("batch_number")
    @classmethod
    def normalize_batch_number(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) < 3:
            raise ValueError("Batch number must be at least 3 characters.")
        return cleaned

    @field_validator("purchase_cost")
    @classmethod
    def validate_batch_cost(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Purchase cost must be a finite number greater than 0.")
        return round(value, 2)

    @field_validator("manufacturing_date")
    @classmethod
    def validate_manufacturing_date(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("manufacturing_date cannot be in the future.")
        return value

    @model_validator(mode="after")
    def validate_dates(self) -> "_BatchBase":
        if self.expiry_date <= self.manufacturing_date:
            raise ValueError("expiry_date must be after manufacturing_date.")
        return self


class BatchCreate(_BatchBase):
    """Validated batch creation payload."""


class BatchUpdate(_BatchBase):
    """Validated batch update payload."""


class SaleItemCreate(BaseModel):
    """Individual line item inside a recorded sale."""

    product_id: int = Field(..., gt=0)
    batch_id: int | None = Field(default=None, gt=0)
    quantity: int = Field(..., gt=0)
    unit_price: float = Field(..., gt=0)

    @field_validator("unit_price")
    @classmethod
    def validate_unit_price(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0:
            raise ValueError("unit_price must be a finite number greater than 0.")
        return round(value, 2)


class SaleCreate(BaseModel):
    """Validated sale transaction payload with one or more sale items."""

    invoice_number: str = Field(..., min_length=3, max_length=64)
    user_id: int | None = Field(default=None, gt=0)
    channel: str = Field(default="In-Store POS", max_length=40)
    sold_at: datetime | None = Field(default=None)
    items: list[SaleItemCreate] = Field(..., min_length=1)

    @field_validator("invoice_number", "channel")
    @classmethod
    def strip_sale_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty.")
        return cleaned


class StockInRequest(BaseModel):
    """Validated stock-in request against a specific batch."""

    batch_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0)
    user_id: int | None = Field(default=None, gt=0)
    reason: str = Field(default="Supplier restock", min_length=2, max_length=200)


class StockOutRequest(BaseModel):
    """Validated stock-out / quarantine / disposal request against a batch."""

    batch_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0)
    movement_type: Literal["OUT", "ADJUSTMENT", "QUARANTINE", "EXPIRED_DISPOSAL"] = "OUT"
    user_id: int | None = Field(default=None, gt=0)
    reason: str = Field(default="Manual stock deduction", min_length=2, max_length=200)


class MarketingCampaignCreate(BaseModel):
    """Validated marketing campaign payload."""

    title: str = Field(..., min_length=2, max_length=150)
    channel: str = Field(..., min_length=2, max_length=80)
    target_product_id: int | None = Field(default=None, gt=0)
    related_product_id: int | None = Field(default=None, gt=0)
    discount_pct: float = Field(default=0, ge=0, le=100)
    expected_uplift: str | None = Field(default=None, max_length=120)


class AIRecommendationCreate(BaseModel):
    """Validated AI recommendation payload."""

    product_id: int = Field(..., gt=0)
    batch_id: int | None = Field(default=None, gt=0)
    recommendation_type: str = Field(..., min_length=2, max_length=64)
    recommended_action: str = Field(..., min_length=3, max_length=300)
    rationale: str = Field(..., min_length=3, max_length=500)
    discount_pct: float = Field(default=0, ge=0, le=100)
    confidence_score: float = Field(default=0.85, ge=0, le=1)
    projected_impact: str | None = Field(default=None, max_length=120)

    @field_validator("recommendation_type")
    @classmethod
    def normalize_type(cls, value: str) -> str:
        return value.strip().lower()


class ApprovalUpdate(BaseModel):
    """Updates approval status for marketing campaigns or AI recommendations."""

    approval_status: Literal["pending", "approved", "rejected"]
    approved_by: int | None = Field(default=None, gt=0)


class GroqRecommendationItem(BaseModel):
    """Single structured recommendation returned by Groq Cloud."""

    batch_id: int | None = Field(default=None, gt=0)
    batch_number: str = Field(default="", max_length=64)
    product_id: int = Field(..., gt=0)
    product_name: str = Field(..., min_length=1, max_length=150)
    recommendation_type: Literal["quarantine", "markdown", "bundle", "reorder_reduction"]
    recommended_action: str = Field(..., min_length=3, max_length=300)
    rationale: str = Field(..., min_length=3, max_length=500)
    discount_pct: float = Field(default=0, ge=0, le=100)
    confidence_score: float = Field(default=0.85, ge=0, le=1)
    projected_impact: str = Field(default="", max_length=150)


class GroqMitigationPlan(BaseModel):
    """Structured JSON mitigation plan generated by Groq Cloud."""

    summary: str = Field(..., min_length=3, max_length=600)
    recommendations: list[GroqRecommendationItem] = Field(default_factory=list)


class GroqRiskExplanation(BaseModel):
    """Structured JSON explanation for one product's expiry risk."""

    headline: str = Field(..., min_length=3, max_length=200)
    risk_explanation: str = Field(..., min_length=5, max_length=800)
    staff_checklist: list[str] = Field(default_factory=list)
    compliance_warning: str = Field(default="", max_length=400)


class GroqAssistantReply(BaseModel):
    """Structured JSON response for the store manager assistant."""

    reply: str = Field(..., min_length=3, max_length=1500)
    highlights: list[str] = Field(default_factory=list)
    safety_note: str = Field(default="", max_length=400)


class AIChatRequest(BaseModel):
    """Validated user question for the SmartShelf AI assistant."""

    question: str = Field(..., min_length=2, max_length=600)
    use_semantic_retrieval: bool = Field(default=True)
    semantic_top_k: int = Field(default=4, ge=1, le=12)

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Question must contain at least 2 non-space characters.")
        return cleaned


class AIExplainProductRequest(BaseModel):
    """Request payload for explaining a product's expiry & stock profile."""

    product_id: int = Field(..., gt=0)


class AIGenerateRecommendationsRequest(BaseModel):
    """Optional parameters for generating and persisting AI recommendations."""

    persist: bool = Field(default=True)
    max_batches: int = Field(default=10, ge=1, le=25)


class GroqInventoryRecommendation(BaseModel):
    """Structured recommendation produced by the Inventory Monitoring Agent."""

    product_id: int | None = Field(default=None, gt=0)
    sku: str = Field(default="", max_length=32)
    product_name: str = Field(..., min_length=1, max_length=150)
    category: Literal["low_stock", "excess_stock", "unusual_change", "multi_batch", "health"]
    priority: Literal["high", "medium", "low"]
    action: str = Field(..., min_length=3, max_length=300)
    rationale: str = Field(..., min_length=3, max_length=500)


class GroqInventoryAnalysis(BaseModel):
    """Structured JSON narrative and recommendations for Inventory Monitoring Agent."""

    executive_summary: str = Field(..., min_length=3, max_length=500)
    explanation: str = Field(..., min_length=3, max_length=1000)
    recommendations: list[GroqInventoryRecommendation] = Field(default_factory=list)
    watchouts: list[str] = Field(default_factory=list)


class InventoryMonitorAnalyzeRequest(BaseModel):
    """Configuration options for running the Inventory Monitoring Agent."""

    include_ai: bool = Field(default=True)
    excess_multiplier: int = Field(default=4, ge=2, le=20)
    persist_recommendations: bool = Field(default=False)


class GroqExpiryPreventionAction(BaseModel):
    """Structured prevention recommendation returned by Groq for an at-risk batch."""

    batch_id: int | None = Field(default=None, gt=0)
    batch_number: str = Field(default="", max_length=64)
    product_id: int | None = Field(default=None, gt=0)
    product_name: str = Field(..., min_length=1, max_length=150)
    strategy_type: Literal["quarantine", "markdown", "bundle", "fefo_rotation", "reorder_cut"]
    priority: Literal["high", "medium", "low"]
    action: str = Field(..., min_length=3, max_length=300)
    rationale: str = Field(..., min_length=3, max_length=500)


class GroqExpiryPredictionAnalysis(BaseModel):
    """Structured JSON narrative and prevention recommendations from Groq."""

    executive_summary: str = Field(..., min_length=3, max_length=600)
    explanation: str = Field(..., min_length=3, max_length=1200)
    uncertainty_summary: str = Field(..., min_length=3, max_length=500)
    recommendations: list[GroqExpiryPreventionAction] = Field(default_factory=list)


class ExpiryPredictionAnalyzeRequest(BaseModel):
    """Options for running the Expiry Prediction Agent."""

    include_ai: bool = Field(default=True)
    lookback_days: int = Field(default=30, ge=7, le=90)
    persist_recommendations: bool = Field(default=False)


class GroqStockRotationBrief(BaseModel):
    """Structured JSON FEFO explanation produced by Groq for Stock Rotation Agent."""

    executive_summary: str = Field(..., min_length=3, max_length=500)
    explanation: str = Field(..., min_length=3, max_length=1000)
    floor_priorities: list[str] = Field(default_factory=list)


class StockRotationLogCreate(BaseModel):
    """Validated payload for recording a shelf FEFO rotation action."""

    product_id: int = Field(..., gt=0)
    batch_id: int = Field(..., gt=0)
    action_taken: str = Field(..., min_length=3, max_length=200)
    notes: str | None = Field(default=None, max_length=400)

    @field_validator("action_taken")
    @classmethod
    def clean_action(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("action_taken must be at least 3 characters.")
        return cleaned


class GroqWastageSuggestion(BaseModel):
    """Structured wastage reduction suggestion from Groq."""

    title: str = Field(..., min_length=3, max_length=160)
    target: str = Field(..., min_length=2, max_length=150)
    action: str = Field(..., min_length=3, max_length=320)
    estimated_impact: str = Field(default="", max_length=160)


class GroqPurchasingSuggestion(BaseModel):
    """Structured purchasing improvement suggestion from Groq."""

    title: str = Field(..., min_length=3, max_length=160)
    target: str = Field(..., min_length=2, max_length=150)
    order_adjustment: str = Field(..., min_length=3, max_length=320)
    rationale: str = Field(..., min_length=3, max_length=400)


class GroqProductPerformanceNote(BaseModel):
    """Natural-language explanation for a fast-moving, slow-moving, or at-risk product."""

    sku: str = Field(default="", max_length=32)
    product_name: str = Field(..., min_length=1, max_length=150)
    performance_tier: Literal["fast_moving", "slow_moving", "shortage", "wastage_risk", "balanced"]
    explanation: str = Field(..., min_length=3, max_length=400)


class GroqInventoryInsights(BaseModel):
    """Structured JSON insights produced by Groq for InventoryInsightsAgent."""

    daily_insights: list[str] = Field(default_factory=list)
    weekly_summary: str = Field(..., min_length=3, max_length=1000)
    wastage_reduction_suggestions: list[GroqWastageSuggestion] = Field(default_factory=list)
    purchasing_improvement_suggestions: list[GroqPurchasingSuggestion] = Field(default_factory=list)
    product_performance_explanations: list[GroqProductPerformanceNote] = Field(default_factory=list)


class InventoryInsightsRequest(BaseModel):
    """Optional parameters for running the Inventory Insights Agent."""

    include_ai: bool = Field(default=True)
    lookback_days: int = Field(default=30, ge=7, le=90)


class GroqMarketingCampaignAdvice(BaseModel):
    """Structured campaign recommendation interpreted by Groq from Python profit models."""

    title: str = Field(..., min_length=3, max_length=160)
    target_product: str = Field(..., min_length=2, max_length=150)
    recommended_strategy: Literal[
        "regular_pricing",
        "individual_discount",
        "combo_offer",
        "stock_clearance",
        "quarantine_do_not_sell",
    ]
    rationale: str = Field(..., min_length=3, max_length=500)


class GroqSalesMarketingInsights(BaseModel):
    """Structured JSON interpretation produced by Groq for Sales & Marketing Strategy Agent."""

    executive_summary: str = Field(..., min_length=3, max_length=600)
    strategy_explanation: str = Field(..., min_length=3, max_length=1200)
    assumption_notice: str = Field(..., min_length=3, max_length=500)
    campaign_recommendations: list[GroqMarketingCampaignAdvice] = Field(default_factory=list)


class SalesMarketingAnalyzeRequest(BaseModel):
    """Options for running the Sales & Marketing Strategy Agent."""

    include_ai: bool = Field(default=True)
    create_draft_campaigns: bool = Field(default=False)
    default_campaign_cost: float = Field(default=3.0, ge=0.0, le=500.0)


class GroqPreventionBrief(BaseModel):
    """Structured JSON executive summary from Groq covering all 8 Prevention Strategies."""

    executive_summary: str = Field(..., min_length=3, max_length=600)
    strategy_narrative: str = Field(..., min_length=3, max_length=1200)
    owner_action_priorities: list[str] = Field(default_factory=list)


class PreventionStrategiesAnalyzeRequest(BaseModel):
    """Options for running the 8-strategy Prevention Strategies Agent."""

    include_ai: bool = Field(default=True)


SemanticSourceType = Literal[
    "products",
    "sales",
    "inventory_insights",
    "marketing_strategies",
    "recommendations",
]


class SemanticSyncRequest(BaseModel):
    """Options for synchronizing the ChromaDB / FAISS vector index with SQLite3 records."""

    force_rebuild: bool = Field(default=False)


class SemanticSearchRequest(BaseModel):
    """Semantic similarity query across SQLite-backed SmartShelf AI records."""

    query: str = Field(..., min_length=2, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)
    source_types: list[SemanticSourceType] | None = Field(default=None)
    min_score: float = Field(default=0.12, ge=-1.0, le=1.0)

    @field_validator("query")
    @classmethod
    def clean_semantic_query(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Search query must be at least 2 non-space characters.")
        return cleaned


class SemanticAskRequest(BaseModel):
    """Natural-language question grounded in FAISS semantic retrieval + Groq Cloud."""

    question: str = Field(..., min_length=2, max_length=600)
    top_k: int = Field(default=5, ge=1, le=15)
    source_types: list[SemanticSourceType] | None = Field(default=None)
    min_score: float = Field(default=0.10, ge=-1.0, le=1.0)
    include_ai: bool = Field(default=True)

    @field_validator("question")
    @classmethod
    def clean_semantic_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Question must be at least 2 non-space characters.")
        return cleaned


class GroqSemanticGroundedAnswer(BaseModel):
    """Structured Groq answer grounded strictly in retrieved SQLite-backed context."""

    answer: str = Field(..., min_length=3, max_length=1500)
    highlights: list[str] = Field(default_factory=list)
    cited_sources: list[str] = Field(default_factory=list)
    safety_note: str = Field(default="", max_length=400)


class SemanticRecommendRequest(BaseModel):
    """Request for AI-powered product recommendations grounded in ChromaDB products & sales."""

    query: str | None = Field(default=None, max_length=500)
    product_id: int | None = Field(default=None, gt=0)
    top_k: int = Field(default=5, ge=1, le=15)
    min_score: float = Field(default=0.05, ge=-1.0, le=1.0)
    include_ai: bool = Field(default=True)

    @model_validator(mode="after")
    def validate_query_or_product(self) -> "SemanticRecommendRequest":
        cleaned = (self.query or "").strip()
        if not cleaned and self.product_id is None:
            raise ValueError("Provide either a natural-language query or a product_id.")
        if cleaned and len(cleaned) < 2 and self.product_id is None:
            raise ValueError("Search query must be at least 2 non-space characters.")
        self.query = cleaned or None
        return self


class GroqSemanticProductRecommendationItem(BaseModel):
    """Single AI-recommended product grounded in SQLite3 + vector similarity."""

    product_id: int = Field(..., gt=0)
    product_name: str = Field(..., min_length=1, max_length=200)
    recommendation_reason: str = Field(..., min_length=3, max_length=600)
    suggested_action: str = Field(..., min_length=3, max_length=400)


class GroqSemanticProductRecommendations(BaseModel):
    """Structured Groq response for AI-powered product recommendations."""

    summary: str = Field(..., min_length=3, max_length=1200)
    recommendations: list[GroqSemanticProductRecommendationItem] = Field(default_factory=list)
    sales_insight: str = Field(default="", max_length=600)
    safety_note: str = Field(default="", max_length=400)


class WorkflowRunRequest(BaseModel):
    """Options for executing the end-to-end coordinated SmartShelf AI workflow."""

    include_ai: bool = Field(default=True)
    create_draft_campaigns: bool = Field(default=True)
    lookback_days: int = Field(default=30, ge=7, le=90)
    excess_multiplier: int = Field(default=4, ge=2, le=20)
    default_campaign_cost: float = Field(default=3.0, ge=0.0, le=500.0)
    trigger: str = Field(default="manual", min_length=2, max_length=60)
    fail_fast: bool = Field(default=False)


class UserRegisterRequest(BaseModel):
    """Validated account registration payload."""

    name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    role: Literal["owner", "manager", "staff"] = Field(default="manager")

    @field_validator("name")
    @classmethod
    def clean_user_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Name must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def clean_user_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
            raise ValueError("Enter a valid email address.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, value: str) -> str:
        if len(value.strip()) < 8:
            raise ValueError("Password must be at least 8 non-space characters.")
        if not any(ch.isalpha() for ch in value) or not any(ch.isdigit() for ch in value):
            raise ValueError("Password must include at least one letter and one digit.")
        return value


class UserLoginRequest(BaseModel):
    """Validated login credentials."""

    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_login_email(cls, value: str) -> str:
        return value.strip().lower()


class GoogleAuthRequest(BaseModel):
    """Google Identity Services ID token payload for sign-up/sign-in."""

    credential: str = Field(..., min_length=20, max_length=8192)
    role: Literal["owner", "manager", "staff"] = Field(default="manager")


# ==============================================================================
# Expiry-Based Recipe Combo Optimization Schemas
# ==============================================================================


class RecipeAlternativeInput(BaseModel):
    """Inline alternative ingredient mapping when creating/adding an ingredient."""

    alternative_product_id: int = Field(..., ge=1)
    approved: bool = Field(default=True)


class RecipeIngredientInput(BaseModel):
    """Ingredient entry for a recipe referencing an existing Product ID."""

    product_id: int = Field(..., ge=1)
    required_quantity: float = Field(..., gt=0, le=100000)
    unit: str = Field(default="units", min_length=1, max_length=32)
    is_optional: bool = Field(default=False)
    alternatives: list[RecipeAlternativeInput] = Field(default_factory=list)

    @field_validator("unit", mode="before")
    @classmethod
    def _clean_unit(cls, value: str) -> str:
        text = str(value or "units").strip()
        return text or "units"


class RecipeCreate(BaseModel):
    """Create a database-backed recipe with optional initial ingredients."""

    name: str = Field(..., min_length=2, max_length=120)
    description: str | None = Field(default="", max_length=1000)
    preparation_instructions: str | None = Field(default="", max_length=4000)
    ingredients: list[RecipeIngredientInput] = Field(default_factory=list)

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        text = str(value or "").strip()
        if len(text) < 2:
            raise ValueError("Recipe name must be at least 2 characters.")
        return text


class RecipeUpdate(BaseModel):
    """Partial update payload for a recipe."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    preparation_instructions: str | None = Field(default=None, max_length=4000)


class RecipeIngredientAdd(RecipeIngredientInput):
    """Payload to add an ingredient row to an existing recipe."""


class RecipeAlternativeCreate(BaseModel):
    """Create an alternative product link for a recipe ingredient."""

    alternative_product_id: int = Field(..., ge=1)
    approved: bool = Field(default=True)


class RecipeAlternativeUpdate(BaseModel):
    """Approve or disapprove an ingredient alternative."""

    approved: bool


class RecipeComboOptimizeRequest(BaseModel):
    """Parameters for running expiry-based recipe combo optimization."""

    expiry_window_days: int = Field(default=3, ge=1, le=30)
    include_ai: bool = Field(default=False)
    max_combos_per_recipe: int = Field(default=3, ge=1, le=10)
    cannibalization_rate: float = Field(default=0.25, ge=0.0, le=0.9)


class RecipeComboUpdate(BaseModel):
    """Edit suggested price, name, or reason on a generated recipe combo."""

    combo_name: str | None = Field(default=None, min_length=2, max_length=160)
    suggested_price: float | None = Field(default=None, gt=0, le=1000000)
    recommendation_reason: str | None = Field(default=None, max_length=2000)


class RecipeComboStatusUpdate(BaseModel):
    """Owner/manager lifecycle transition for a recipe combo offer."""

    status: Literal[
        "Recommended",
        "Pending Approval",
        "Approved",
        "Active",
        "Rejected",
        "Expired",
    ]
    reviewed_by: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=500)


class GroqRecipeComboExplanation(BaseModel):
    """Structured explanation returned by Groq for an already-priced combo."""

    explanation: str = Field(..., min_length=5, max_length=800)
    promotional_angle: str = Field(..., min_length=5, max_length=400)


# ==============================================================================
# ML-Based Universal Document Learning & Product Import Schemas
# ==============================================================================

StandardImportField = Literal[
    "product_id",
    "sku",
    "name",
    "category",
    "brand",
    "quantity",
    "unit",
    "purchase_cost",
    "selling_price",
    "expiry_date",
    "manufacturing_date",
    "supplier_name",
    "batch_number",
    "barcode",
    "aisle",
    "description",
    "low_stock_threshold",
    "ignore",
]


class DocumentFieldMappingItem(BaseModel):
    """Single source-column -> SmartShelf target-field mapping prediction or override."""

    source_column: str = Field(..., min_length=1, max_length=160)
    target_field: StandardImportField
    predicted_field: StandardImportField = Field(default="ignore")
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    confirmed: bool = Field(default=False)


class DocumentFeedbackRequest(BaseModel):
    """Manager corrections and confirmed field mappings for continuous ML learning."""

    mappings: list[DocumentFieldMappingItem] = Field(..., min_length=1)
    save_as_verified_examples: bool = Field(default=True)
    retrain_if_ready: bool = Field(default=True)


class DocumentRowUpdateItem(BaseModel):
    """Edited staging row fields submitted by manager before confirmation import."""

    row_id: int = Field(..., ge=1)
    mapped_fields: dict[str, Any] = Field(default_factory=dict)
    remove: bool = Field(default=False)


class DocumentRowsUpdateRequest(BaseModel):
    """Batch edits or removals of extracted rows in a document import job."""

    rows: list[DocumentRowUpdateItem] = Field(..., min_length=1)


class DocumentConfirmImportRequest(BaseModel):
    """Manager confirmation request to validate and persist approved rows to Turso/SQLite."""

    row_ids: list[int] | None = Field(default=None)
    import_valid_only: bool = Field(default=True)
    create_missing_suppliers: bool = Field(default=True)
    allow_duplicates: bool = Field(default=False)


class MLThresholdsUpdateRequest(BaseModel):
    """Configurable confidence thresholds for High / Medium / Low field-mapping tiers."""

    high_threshold: float = Field(default=0.78, ge=0.5, le=0.98)
    medium_threshold: float = Field(default=0.50, ge=0.2, le=0.9)









