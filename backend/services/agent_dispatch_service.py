"""Service-layer agent dispatch contracts preventing direct agent-to-agent module coupling."""

from typing import Any

from services.groq_service import GroqService


def run_inventory_monitoring(
    *,
    include_ai_explanation: bool = False,
    excess_multiplier: int = 4,
    persist_recommendations: bool = False,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """Service contract executing InventoryMonitoringAgent on SQLite3 stock data."""
    from agents.inventory_monitoring_agent import inventory_monitoring_agent

    return inventory_monitoring_agent.run(
        include_ai_explanation=include_ai_explanation,
        excess_multiplier=excess_multiplier,
        persist_recommendations=persist_recommendations,
        llm=llm,
    )


def run_expiry_prediction(
    *,
    include_ai_explanation: bool = False,
    lookback_days: int = 30,
    persist_recommendations: bool = False,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """Service contract executing ExpiryPredictionAgent on SQLite3 batches & sales velocity."""
    from agents.expiry_prediction_agent import expiry_prediction_agent

    return expiry_prediction_agent.run(
        include_ai_explanation=include_ai_explanation,
        lookback_days=lookback_days,
        persist_recommendations=persist_recommendations,
        llm=llm,
    )


def run_alert_generation(*, trigger: str = "service") -> dict[str, Any]:
    """Service contract executing AlertAgent expiry & low-stock monitoring + daily summary sync."""
    from agents.alert_agent import alert_agent

    return alert_agent.run(trigger=trigger)


def run_stock_rotation(
    *,
    include_ai_explanation: bool = False,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """Service contract executing FEFO StockRotationAgent strictly on non-expired batches."""
    from agents.stock_rotation_agent import stock_rotation_agent

    return stock_rotation_agent.run(
        include_ai_explanation=include_ai_explanation,
        llm=llm,
    )


def record_stock_rotation_action(payload: Any) -> dict[str, Any]:
    """Service contract recording a shelf FEFO stock rotation action in SQLite3."""
    from agents.stock_rotation_agent import stock_rotation_agent

    return stock_rotation_agent.record_rotation_action(payload)


def run_inventory_insights(
    *,
    include_ai_explanation: bool = False,
    lookback_days: int = 30,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """Service contract executing holistic InventoryInsightsAgent analytics."""
    from agents.inventory_insights_agent import inventory_insights_agent

    return inventory_insights_agent.run(
        include_ai_explanation=include_ai_explanation,
        lookback_days=lookback_days,
        llm=llm,
    )


def run_product_relationship_analysis(
    *,
    expiry_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Service contract discovering factual SQLite3 co-purchases & complementary near-expiry pairs."""
    from agents.sales_marketing_agent import sales_marketing_agent

    resolved_expiry = expiry_report or run_expiry_prediction(include_ai_explanation=False)
    return sales_marketing_agent.analyze_relationships_only(
        expiry_report=resolved_expiry,
    )


def run_sales_marketing(
    *,
    include_ai_explanation: bool = False,
    create_draft_campaigns: bool = False,
    default_campaign_cost: float = 3.0,
    expiry_report: dict[str, Any] | None = None,
    inventory_report: dict[str, Any] | None = None,
    precomputed_relationships: list[dict[str, Any]] | None = None,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """Service contract executing Sales & Marketing profit optimization + draft campaigns."""
    from agents.sales_marketing_agent import sales_marketing_agent

    return sales_marketing_agent.run(
        include_ai_explanation=include_ai_explanation,
        create_draft_campaigns=create_draft_campaigns,
        default_campaign_cost=default_campaign_cost,
        expiry_report=expiry_report,
        inventory_report=inventory_report,
        precomputed_relationships=precomputed_relationships,
        llm=llm,
    )


def run_prevention_strategies(
    *,
    include_ai_explanation: bool = False,
    stage_reports: dict[str, dict[str, Any]] | None = None,
    llm: GroqService | None = None,
) -> dict[str, Any]:
    """Service contract executing the 8-strategy Prevention Strategies module."""
    from agents.prevention_strategies_agent import prevention_strategies_agent

    return prevention_strategies_agent.run(
        include_ai_explanation=include_ai_explanation,
        stage_reports=stage_reports,
        llm=llm,
    )
