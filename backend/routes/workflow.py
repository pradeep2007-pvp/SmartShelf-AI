"""FastAPI routes exposing the coordinated end-to-end SmartShelf AI workflow & execution logs."""

from fastapi import APIRouter, Depends, Path, Query

from schemas import ApprovalUpdate, WorkflowRunRequest
from services import auth_service, workflow_service

router = APIRouter(prefix="/api/workflow", tags=["Coordinated Workflow"])


@router.get(
    "/status",
    summary="Inspect coordinated workflow execution history, stage telemetry, and owner approval queue",
)
def get_workflow_status(limit: int = Query(default=10, ge=1, le=50)):
    return workflow_service.get_workflow_status(limit=limit)


@router.post(
    "/run",
    summary="Run the full 10-step coordinated SmartShelf AI pipeline from SQLite3 to owner approval",
)
def run_workflow(payload: WorkflowRunRequest | None = None):
    req = payload or WorkflowRunRequest()
    return workflow_service.run_coordinated_workflow(
        include_ai=req.include_ai,
        create_draft_campaigns=req.create_draft_campaigns,
        lookback_days=req.lookback_days,
        excess_multiplier=req.excess_multiplier,
        default_campaign_cost=req.default_campaign_cost,
        trigger=req.trigger,
        fail_fast=req.fail_fast,
    )


@router.get(
    "/runs/{run_id}",
    summary="Inspect logs and per-stage outcomes for one workflow run",
)
def get_workflow_run_details(run_id: int = Path(..., gt=0)):
    return workflow_service.get_workflow_run(run_id)


@router.patch(
    "/approvals/recommendations/{recommendation_id}",
    summary="Shop-owner approval or rejection for a workflow prevention recommendation",
)
def approve_recommendation(
    payload: ApprovalUpdate,
    recommendation_id: int = Path(..., gt=0),
    _: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return workflow_service.approve_workflow_recommendation(recommendation_id, payload)


@router.patch(
    "/approvals/campaigns/{campaign_id}",
    summary="Shop-owner approval or rejection for a workflow marketing campaign",
)
def approve_campaign(
    payload: ApprovalUpdate,
    campaign_id: int = Path(..., gt=0),
    _: dict | None = Depends(auth_service.require_owner_approval_role),
):
    return workflow_service.approve_workflow_campaign(campaign_id, payload)
