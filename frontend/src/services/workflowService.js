import { apiRequest, IS_API_CONNECTED } from './apiClient.js';

/**
 * Frontend client for the coordinated end-to-end SmartShelf AI workflow endpoints.
 */
export async function getCoordinatedWorkflowStatus({ limit = 10 } = {}) {
  if (!IS_API_CONNECTED) {
    return {
      latest_run: null,
      execution_history: [],
      approval_queue: {
        approval_required: true,
        auto_modify_disabled: true,
        recommendations_summary: { total: 0, pending: 0, approved: 0, rejected: 0 },
        campaigns_summary: { total: 0, pending: 0, approved: 0, rejected: 0 },
        pending_recommendations: [],
        pending_campaigns: [],
        all_campaigns: [],
      },
      architecture: {
        communication_pattern: 'service_contracts',
        direct_agent_to_agent_imports: 0,
        auto_modify_disabled: true,
      },
    };
  }
  return apiRequest(`/api/workflow/status?limit=${encodeURIComponent(limit)}`);
}

export async function runCoordinatedWorkflow({
  includeAi = true,
  createDraftCampaigns = true,
  lookbackDays = 30,
  excessMultiplier = 4,
  defaultCampaignCost = 3.0,
  trigger = 'ui_pipeline',
  failFast = false,
} = {}) {
  if (!IS_API_CONNECTED) {
    throw new Error('Connect the FastAPI backend to execute the coordinated workflow.');
  }
  return apiRequest('/api/workflow/run', {
    method: 'POST',
    timeoutMs: 15000,
    body: JSON.stringify({
      include_ai: includeAi,
      create_draft_campaigns: createDraftCampaigns,
      lookback_days: lookbackDays,
      excess_multiplier: excessMultiplier,
      default_campaign_cost: defaultCampaignCost,
      trigger,
      fail_fast: failFast,
    }),
  });
}

export async function getWorkflowJobStatus(jobId) {
  if (!IS_API_CONNECTED) return null;
  return apiRequest(`/api/workflow/status/${encodeURIComponent(jobId)}`, {
    timeoutMs: 15000,
  });
}

export async function getWorkflowJobLogs(jobId) {
  if (!IS_API_CONNECTED) return null;
  return apiRequest(`/api/workflow/logs/${encodeURIComponent(jobId)}`, {
    timeoutMs: 15000,
  });
}

export async function getLatestWorkflowJob() {
  if (!IS_API_CONNECTED) return { job: null };
  return apiRequest('/api/workflow/latest', {
    timeoutMs: 15000,
  });
}

export async function retryWorkflowJob(jobId) {
  if (!IS_API_CONNECTED) {
    throw new Error('Connect the FastAPI backend to retry workflow stages.');
  }
  return apiRequest(`/api/workflow/retry/${encodeURIComponent(jobId)}`, {
    method: 'POST',
    timeoutMs: 15000,
  });
}

export async function approveWorkflowRecommendation(id, approvalStatus) {
  return apiRequest(`/api/workflow/approvals/recommendations/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify({ approval_status: approvalStatus }),
  });
}

export async function approveWorkflowCampaign(id, approvalStatus) {
  return apiRequest(`/api/workflow/approvals/campaigns/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify({ approval_status: approvalStatus }),
  });
}
