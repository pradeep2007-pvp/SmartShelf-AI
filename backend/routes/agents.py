"""FastAPI endpoints exposing specialized SmartShelf AI agents through service contracts."""

from fastapi import APIRouter, Depends, Query

from schemas import (
    ApprovalUpdate,
    ExpiryPredictionAnalyzeRequest,
    InventoryInsightsRequest,
    InventoryMonitorAnalyzeRequest,
    PreventionStrategiesAnalyzeRequest,
    SalesMarketingAnalyzeRequest,
    StockRotationLogCreate,
)
from services import agent_dispatch_service, auth_service, sqlite_service
from services.scheduler_service import alert_scheduler

router = APIRouter(prefix="/api/agents", tags=["AI Agents"])


@router.get(
    "/inventory-monitor",
    summary="Run the Inventory Monitoring Agent on SQLite3 stock data",
)
def get_inventory_monitor_report(
    include_ai: bool = Query(
        default=True,
        description="Include Groq natural-language explanation when configured",
    ),
    excess_multiplier: int = Query(default=4, ge=2, le=20),
):
    return agent_dispatch_service.run_inventory_monitoring(
        include_ai_explanation=include_ai,
        excess_multiplier=excess_multiplier,
    )


@router.post(
    "/inventory-monitor/analyze",
    summary="Execute Inventory Monitoring Agent and optionally persist recommendations",
)
def analyze_inventory_monitor(payload: InventoryMonitorAnalyzeRequest):
    return agent_dispatch_service.run_inventory_monitoring(
        include_ai_explanation=payload.include_ai,
        excess_multiplier=payload.excess_multiplier,
        persist_recommendations=payload.persist_recommendations,
    )


@router.get(
    "/expiry-prediction",
    summary="Run the Expiry Prediction Agent to estimate unsold stock and wastage cost",
)
def get_expiry_prediction_report(
    include_ai: bool = Query(
        default=True,
        description="Include Groq natural-language explanation when configured",
    ),
    lookback_days: int = Query(default=30, ge=7, le=90),
):
    return agent_dispatch_service.run_expiry_prediction(
        include_ai_explanation=include_ai,
        lookback_days=lookback_days,
    )


@router.post(
    "/expiry-prediction/analyze",
    summary="Execute Expiry Prediction Agent and optionally persist prevention recommendations",
)
def analyze_expiry_predictions(payload: ExpiryPredictionAnalyzeRequest):
    return agent_dispatch_service.run_expiry_prediction(
        include_ai_explanation=payload.include_ai,
        lookback_days=payload.lookback_days,
        persist_recommendations=payload.persist_recommendations,
    )


@router.get(
    "/alerts-monitor",
    summary="Inspect Alert Agent status, background scheduler telemetry, and daily summaries",
)
def get_alert_agent_report():
    report = (
        alert_scheduler.trigger_now()
        if alert_scheduler.get_status()["run_count"] == 0
        else agent_dispatch_service.run_alert_generation(trigger="status_view")
    )
    return {
        **report,
        "scheduler": alert_scheduler.get_status(),
    }


@router.post(
    "/alerts-monitor/run",
    summary="Trigger an immediate Alert Agent monitoring cycle and update daily inventory summary",
)
def run_alert_agent_now():
    report = alert_scheduler.trigger_now()
    return {
        **report,
        "scheduler": alert_scheduler.get_status(),
    }


@router.get(
    "/stock-rotation",
    summary="Run the FEFO Stock Rotation Agent on active SQLite3 batches",
)
def get_stock_rotation_plan(
    include_ai: bool = Query(
        default=False,
        description="Include optional Groq floor-priority summary when configured",
    ),
):
    return agent_dispatch_service.run_stock_rotation(include_ai_explanation=include_ai)


@router.post(
    "/stock-rotation/history",
    status_code=201,
    summary="Record a FEFO stock rotation action in Stock_Rotation_History",
)
def log_stock_rotation_action(payload: StockRotationLogCreate):
    return agent_dispatch_service.record_stock_rotation_action(payload)


@router.get(
    "/inventory-insights",
    summary="Run the Inventory Insights Agent across SQLite3 inventory, categories, sales, and wastage",
)
def get_inventory_insights(
    include_ai: bool = Query(
        default=True,
        description="Include Groq narrative insights & explanations when configured",
    ),
    lookback_days: int = Query(default=30, ge=7, le=90),
):
    return agent_dispatch_service.run_inventory_insights(
        include_ai_explanation=include_ai,
        lookback_days=lookback_days,
    )


@router.post(
    "/inventory-insights/analyze",
    summary="Trigger Inventory Insights Agent analysis with custom lookback window",
)
def analyze_inventory_insights(payload: InventoryInsightsRequest):
    return agent_dispatch_service.run_inventory_insights(
        include_ai_explanation=payload.include_ai,
        lookback_days=payload.lookback_days,
    )


@router.get(
    "/sales-marketing",
    summary="Run the Sales & Marketing Strategy Agent across SQLite3 co-purchases, expiry predictions, and 4 profit scenarios",
)
def get_sales_marketing_strategy(
    include_ai: bool = Query(
        default=True,
        description="Include Groq interpretation and campaign rationale when configured",
    ),
    default_campaign_cost: float = Query(default=3.0, ge=0.0, le=500.0),
):
    return agent_dispatch_service.run_sales_marketing(
        include_ai_explanation=include_ai,
        default_campaign_cost=default_campaign_cost,
    )


@router.post(
    "/sales-marketing/analyze",
    summary="Run Sales & Marketing Strategy Agent and optionally create pending draft campaigns awaiting owner approval",
)
def analyze_sales_marketing_strategy(payload: SalesMarketingAnalyzeRequest):
    return agent_dispatch_service.run_sales_marketing(
        include_ai_explanation=payload.include_ai,
        create_draft_campaigns=payload.create_draft_campaigns,
        default_campaign_cost=payload.default_campaign_cost,
    )


@router.get(
    "/prevention-strategies",
    summary="Run the 8-strategy Prevention Strategies Agent integrated across all SmartShelf AI agents",
)
def get_prevention_strategies(
    include_ai: bool = Query(
        default=True,
        description="Include Groq narrative synthesis when configured",
    ),
):
    return agent_dispatch_service.run_prevention_strategies(include_ai_explanation=include_ai)


@router.post(
    "/prevention-strategies/analyze",
    summary="Re-sync all 8 Prevention Strategies from live SQLite3 and integrated agents",
)
def analyze_prevention_strategies(payload: PreventionStrategiesAnalyzeRequest):
    return agent_dispatch_service.run_prevention_strategies(
        include_ai_explanation=payload.include_ai
    )


@router.patch(
    "/prevention-strategies/{recommendation_id}/approval",
    summary="Approve or reject a Prevention Strategy recommendation (never auto-modifies prices, stock, or POs)",
)
def update_prevention_recommendation_approval(
    recommendation_id: int,
    payload: ApprovalUpdate,
    _: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return sqlite_service.update_ai_recommendation_approval(recommendation_id, payload)
