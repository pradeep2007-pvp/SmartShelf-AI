"""FastAPI routes exposing the coordinated end-to-end SmartShelf AI workflow & execution logs."""

from fastapi import APIRouter, Depends, Path, Query
from fastapi.concurrency import run_in_threadpool

from schemas import ApprovalUpdate, WorkflowRunRequest
from services import auth_service, workflow_service

router = APIRouter(prefix="/api/workflow", tags=["Coordinated Workflow"])


@router.get(
    "/status",
    summary="Inspect coordinated workflow execution history, stage telemetry, and owner approval queue",
)
async def get_workflow_status(limit: int = Query(default=10, ge=1, le=50)):
    return await run_in_threadpool(workflow_service.get_workflow_status, limit=limit)


@router.get(
    "/latest",
    summary="Get latest asynchronous AI pipeline execution job and live progress",
)
async def get_latest_workflow_job():
    return await run_in_threadpool(workflow_service.get_latest_workflow_job)


@router.get(
    "/status/{job_id}",
    summary="Poll real-time progress and stage-by-stage status for a background pipeline job",
)
async def get_workflow_job_status(job_id: str = Path(..., min_length=4, max_length=80)):
    return await run_in_threadpool(workflow_service.get_workflow_job_status, job_id)


@router.get(
    "/logs/{job_id}",
    summary="Get ordered stage execution logs for a background pipeline job",
)
async def get_workflow_job_logs(job_id: str = Path(..., min_length=4, max_length=80)):
    return await run_in_threadpool(workflow_service.get_workflow_job_logs, job_id)


@router.post(
    "/run",
    summary="Queue the 10-stage Coordinated SmartShelf AI pipeline in the background and return job_id immediately",
)
async def run_workflow(payload: WorkflowRunRequest | None = None):
    req = payload or WorkflowRunRequest()
    return await run_in_threadpool(
        workflow_service.start_workflow_job,
        include_ai=req.include_ai,
        create_draft_campaigns=req.create_draft_campaigns,
        lookback_days=req.lookback_days,
        excess_multiplier=req.excess_multiplier,
        default_campaign_cost=req.default_campaign_cost,
        trigger=req.trigger,
        fail_fast=req.fail_fast,
    )


@router.post(
    "/retry/{job_id}",
    summary="Retry only failed or unfinished stages of a previous workflow job without rerunning completed stages",
)
async def retry_workflow_job(job_id: str = Path(..., min_length=4, max_length=80)):
    return await run_in_threadpool(workflow_service.retry_failed_workflow_stages, job_id)


@router.get(
    "/runs/{run_id}",
    summary="Inspect logs and per-stage outcomes for one workflow run",
)
async def get_workflow_run_details(run_id: int = Path(..., gt=0)):
    return await run_in_threadpool(workflow_service.get_workflow_run, run_id)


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
