import { useEffect, useRef, useState } from 'react';
import {
  CheckCircle2,
  Clock,
  GitBranch,
  Loader2,
  Play,
  RotateCcw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import FormAlert from '../components/auth/FormAlert';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import AlertAgentPanel from '../components/dashboard/AlertAgentPanel';
import ExpiryPredictionPanel from '../components/dashboard/ExpiryPredictionPanel';
import InventoryMonitorPanel from '../components/dashboard/InventoryMonitorPanel';
import { fetchAlertAgentReport } from '../services/alertsService.js';
import { IS_API_CONNECTED } from '../services/apiClient.js';
import { fetchInventoryMonitorReport } from '../services/dashboardService.js';
import { fetchExpiryPredictionReport } from '../services/expiryService.js';
import {
  approveWorkflowCampaign,
  approveWorkflowRecommendation,
  getCoordinatedWorkflowStatus,
  getLatestWorkflowJob,
  getWorkflowJobStatus,
  retryWorkflowJob,
  runCoordinatedWorkflow,
} from '../services/workflowService.js';

const DEFAULT_PIPELINE_STAGES = [
  { step_order: 1, stage_key: 'sqlite_inventory_data', stage_label: 'SQLite / Turso Inventory Data', agent_name: 'DatabaseRepository' },
  { step_order: 2, stage_key: 'inventory_monitoring', stage_label: 'Inventory Monitoring', agent_name: 'InventoryMonitoringAgent' },
  { step_order: 3, stage_key: 'expiry_prediction', stage_label: 'Expiry Prediction', agent_name: 'ExpiryPredictionAgent' },
  { step_order: 4, stage_key: 'alert_generation', stage_label: 'Alert Generation', agent_name: 'AlertAgent' },
  { step_order: 5, stage_key: 'stock_rotation', stage_label: 'FEFO Stock Rotation', agent_name: 'StockRotationAgent' },
  { step_order: 6, stage_key: 'inventory_insights', stage_label: 'Inventory Insights', agent_name: 'InventoryInsightsAgent' },
  { step_order: 7, stage_key: 'product_relationship_analysis', stage_label: 'Product Relationship Analysis', agent_name: 'SalesMarketingAgent(Relationships)' },
  { step_order: 8, stage_key: 'profit_optimization', stage_label: 'Profit Optimization & Marketing', agent_name: 'SalesMarketingAgent' },
  { step_order: 9, stage_key: 'prevention_recommendations', stage_label: 'Prevention Recommendations', agent_name: 'PreventionStrategiesAgent' },
  { step_order: 10, stage_key: 'shop_owner_approval', stage_label: 'Shop-Owner Approval Gate', agent_name: 'ApprovalGovernanceService' },
];

const TERMINAL_JOB_STATUSES = new Set([
  'completed',
  'partially_completed',
  'failed',
  'cancelled',
]);

function statusBadgeVariant(status) {
  if (status === 'completed') return 'green';
  if (status === 'running' || status === 'queued') return 'info';
  if (status === 'completed_with_warnings' || status === 'partially_completed' || status === 'degraded') return 'orange';
  if (status === 'failed') return 'red';
  return 'neutral';
}

function stageCardClass(status) {
  if (status === 'completed') return 'border-emerald-300 bg-emerald-50/70';
  if (status === 'running') return 'border-indigo-400 bg-indigo-50/80 ring-1 ring-indigo-300';
  if (status === 'failed') return 'border-rose-300 bg-rose-50/70';
  return 'border-slate-200 bg-slate-50/70';
}

/**
 * Displays the end-to-end coordinated SmartShelf AI workflow, real-time background job
 * progress polling, execution logs, service-layer stage outputs, and shop-owner approval actions.
 */
export default function AgentInsightsPage() {
  const [workflowStatus, setWorkflowStatus] = useState(null);
  const [activeRun, setActiveRun] = useState(null);
  const [activeJobId, setActiveJobId] = useState(null);
  const [report, setReport] = useState(null);
  const [predictionReport, setPredictionReport] = useState(null);
  const [alertReport, setAlertReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [createDrafts, setCreateDrafts] = useState(true);
  const [includeAi, setIncludeAi] = useState(true);
  const [startingJob, setStartingJob] = useState(false);
  const [actionBusyId, setActionBusyId] = useState('');
  const [error, setError] = useState('');
  const [feedback, setFeedback] = useState('');
  const pollInFlightRef = useRef(false);

  const applyCompletedJobOutputs = (job) => {
    if (!job) return;
    if (job.module_outputs?.inventory_monitoring) {
      setReport(job.module_outputs.inventory_monitoring);
    }
    if (job.module_outputs?.expiry_prediction) {
      setPredictionReport(job.module_outputs.expiry_prediction);
    }
    if (job.module_outputs?.alert_generation) {
      setAlertReport(job.module_outputs.alert_generation);
    }
  };

  useEffect(() => {
    let active = true;
    Promise.all([
      getLatestWorkflowJob().catch(() => null),
      getCoordinatedWorkflowStatus({ limit: 8 }).catch(() => null),
      fetchInventoryMonitorReport({ includeAi: false }).catch(() => null),
      fetchExpiryPredictionReport({ includeAi: false }).catch(() => null),
      fetchAlertAgentReport().catch(() => null),
    ])
      .then(([latestRes, wfRes, invRes, predRes, alertRes]) => {
        if (!active) return;
        setWorkflowStatus(wfRes);
        const latestJob = latestRes?.job || wfRes?.latest_job;
        if (latestJob) {
          setActiveRun(latestJob);
          setActiveJobId(latestJob.job_id);
          applyCompletedJobOutputs(latestJob);
        } else if (wfRes?.latest_run) {
          setActiveRun(wfRes.latest_run);
        }
        if (!latestJob?.module_outputs?.inventory_monitoring && invRes) setReport(invRes);
        if (!latestJob?.module_outputs?.expiry_prediction && predRes) setPredictionReport(predRes);
        if (!latestJob?.module_outputs?.alert_generation && alertRes) setAlertReport(alertRes);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const isJobActive = Boolean(
    activeRun?.job_id && !TERMINAL_JOB_STATUSES.has(activeRun.status),
  );

  // Poll GET /api/workflow/status/{job_id} every 2.5s while active; stop cleanly on terminal status.
  useEffect(() => {
    if (!activeJobId || !IS_API_CONNECTED || !isJobActive) {
      return undefined;
    }

    let cancelled = false;
    pollInFlightRef.current = false;

    const poll = async () => {
      if (cancelled || pollInFlightRef.current) return;
      pollInFlightRef.current = true;
      try {
        const updated = await getWorkflowJobStatus(activeJobId);
        if (cancelled || !updated) return;
        setActiveRun(updated);
        if (TERMINAL_JOB_STATUSES.has(updated.status)) {
          applyCompletedJobOutputs(updated);
          const statusRes = await getCoordinatedWorkflowStatus({ limit: 8 }).catch(() => null);
          if (!cancelled && statusRes) setWorkflowStatus(statusRes);
          if (!cancelled) {
            if (updated.status === 'completed') {
              setFeedback(
                `Pipeline job ${updated.job_id} completed (${updated.completed_stages}/${updated.total_stages} stages).`,
              );
            } else if (updated.status === 'partially_completed') {
              setFeedback(
                `Pipeline job ${updated.job_id} partially completed (${updated.completed_stages} ok, ${updated.failed_stages} failed). You can retry failed stages.`,
              );
            } else if (updated.error_message) {
              setError(`Pipeline job ${updated.job_id} ${updated.status}: ${updated.error_message}`);
            }
          }
        }
      } catch (err) {
        if (!cancelled) {
          setError(err.message || 'Unable to poll pipeline job progress.');
        }
      } finally {
        pollInFlightRef.current = false;
      }
    };

    const intervalId = setInterval(poll, 2500);
    return () => {
      cancelled = true;
      pollInFlightRef.current = false;
      clearInterval(intervalId);
    };
  }, [activeJobId, isJobActive]);

  async function refreshStatusOnly() {
    const [updated, latest] = await Promise.all([
      getCoordinatedWorkflowStatus({ limit: 8 }),
      activeJobId ? getWorkflowJobStatus(activeJobId).catch(() => null) : Promise.resolve(null),
    ]);
    setWorkflowStatus(updated);
    if (latest) {
      setActiveRun(latest);
    } else if (updated?.latest_job) {
      setActiveRun(updated.latest_job);
    }
  }

  async function handleRunPipeline() {
    if (startingJob || isJobActive) return;
    setError('');
    setFeedback('');
    setStartingJob(true);
    try {
      const startRes = await runCoordinatedWorkflow({
        includeAi,
        createDraftCampaigns: createDrafts,
      });
      setActiveJobId(startRes.job_id);
      setActiveRun(startRes);
      setFeedback(
        `Background pipeline queued (Job ID: ${startRes.job_id}). Tracking live stage progress every 2.5s — you can navigate freely.`,
      );
    } catch (err) {
      setError(err.message || 'Could not start background AI pipeline.');
    } finally {
      setStartingJob(false);
    }
  }

  async function handleRetryFailed() {
    if (!activeRun?.job_id || startingJob) return;
    setError('');
    setFeedback('');
    setStartingJob(true);
    try {
      const retryRes = await retryWorkflowJob(activeRun.job_id);
      setActiveRun((prev) => ({
        ...(prev || {}),
        ...retryRes,
        status: 'queued',
        failed_stages: 0,
        error_message: '',
      }));
      setActiveJobId(activeRun.job_id);
      setFeedback(`Retrying failed/pending stages for job ${activeRun.job_id}...`);
    } catch (err) {
      setError(err.message || 'Unable to retry failed workflow stages.');
    } finally {
      setStartingJob(false);
    }
  }

  async function handleRecommendationApproval(recId, status) {
    setActionBusyId(`rec-${recId}`);
    setError('');
    try {
      await approveWorkflowRecommendation(recId, status);
      await refreshStatusOnly();
      setFeedback(`Recommendation #${recId} marked "${status}". No stock or prices were auto-modified.`);
    } catch (err) {
      setError(err.message || 'Unable to update recommendation approval.');
    } finally {
      setActionBusyId('');
    }
  }

  async function handleCampaignApproval(campId, status) {
    setActionBusyId(`camp-${campId}`);
    setError('');
    try {
      await approveWorkflowCampaign(campId, status);
      await refreshStatusOnly();
      setFeedback(`Marketing Campaign #${campId} marked "${status}".`);
    } catch (err) {
      setError(err.message || 'Unable to update campaign approval.');
    } finally {
      setActionBusyId('');
    }
  }

  const displayedStages = activeRun?.stages?.length
    ? activeRun.stages
    : DEFAULT_PIPELINE_STAGES.map((s) => ({ ...s, status: 'pending', duration_ms: null, metrics: {} }));

  const approvalQueue = activeRun?.approval_queue || workflowStatus?.approval_queue;
  const pendingRecs = approvalQueue?.pending_recommendations || [];
  const pendingCampaigns = approvalQueue?.pending_campaigns || [];
  const executionHistory = workflowStatus?.execution_history || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h2 className="text-xl font-bold tracking-tight text-slate-900">
            Coordinated SmartShelf AI Pipeline
          </h2>
          <p className="text-sm text-slate-500">
            Service-orchestrated end-to-end execution across all 7 SmartShelf AI modules with stage logs &amp; owner approval.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <label className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700">
            <input
              type="checkbox"
              checked={includeAi}
              onChange={(e) => setIncludeAi(e.target.checked)}
              className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
            />
            <span>Groq Explanations</span>
          </label>
          <label className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700">
            <input
              type="checkbox"
              checked={createDrafts}
              onChange={(e) => setCreateDrafts(e.target.checked)}
              className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
            />
            <span>Create Draft Campaigns</span>
          </label>

          <button
            type="button"
            onClick={handleRunPipeline}
            disabled={startingJob || isJobActive || !IS_API_CONNECTED}
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white shadow-xs transition-colors hover:bg-emerald-700 disabled:opacity-50"
          >
            {startingJob || isJobActive ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Play className="h-4 w-4" aria-hidden="true" />
            )}
            <span>
              {startingJob
                ? 'Starting Pipeline...'
                : isJobActive
                  ? 'Running in Background...'
                  : 'Run Full AI Pipeline'}
            </span>
          </button>

          {activeRun?.job_id && !isJobActive && Number(activeRun.failed_stages || 0) > 0 && (
            <button
              type="button"
              onClick={handleRetryFailed}
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-800 hover:bg-amber-100"
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Retry Failed Stages</span>
            </button>
          )}
        </div>
      </div>

      <FormAlert type="error" message={error} />
      <FormAlert type="success" message={feedback} />

      <Card
        title="Coordinated Workflow Graph"
        subtitle="Turso/SQLite Inventory → Monitoring → Expiry Prediction → Alerts → Stock Rotation → Insights → Relationships → Profit Optimization → Prevention → Owner Approval"
      >
        {activeRun?.job_id && (
          <div className="mb-4 rounded-xl border border-slate-200 bg-slate-50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono font-semibold text-slate-800">
                  Job: {activeRun.job_id}
                </span>
                <Badge variant={statusBadgeVariant(activeRun.status)}>
                  {activeRun.status}
                </Badge>
                {activeRun.current_stage && (
                  <span className="text-slate-600">
                    Current: <strong>{activeRun.current_stage}</strong>
                  </span>
                )}
              </div>
              <span className="font-semibold text-slate-800">
                {activeRun.progress_percentage ?? 0}% ({activeRun.completed_stages ?? 0}/{activeRun.total_stages ?? 10} completed
                {Number(activeRun.failed_stages || 0) > 0 ? `, ${activeRun.failed_stages} failed` : ''})
              </span>
            </div>
            <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
              <div
                className={`h-full transition-all duration-300 ${
                  Number(activeRun.failed_stages || 0) > 0 && !isJobActive
                    ? 'bg-amber-500'
                    : activeRun.status === 'failed'
                      ? 'bg-rose-600'
                      : 'bg-emerald-600'
                }`}
                style={{ width: `${activeRun.progress_percentage ?? 0}%` }}
              />
            </div>
          </div>
        )}

        <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-slate-600">
          <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
            <GitBranch className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
            Service Contracts · Direct Agent-to-Agent Imports: 0
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-1 font-medium text-emerald-700">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Advisory Only · Shop-Owner Approval Required
          </span>
        </div>

        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
          {displayedStages.map((stage) => (
            <article
              key={`${stage.step_order}-${stage.stage_key}`}
              className={`flex flex-col justify-between rounded-lg border p-3.5 transition-colors ${stageCardClass(stage.status)}`}
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                    Step {stage.step_order}
                  </span>
                  <Badge variant={statusBadgeVariant(stage.status)}>
                    <span className="inline-flex items-center gap-1">
                      {stage.status === 'running' && (
                        <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                      )}
                      {stage.status}
                    </span>
                  </Badge>
                </div>
                <h3 className="mt-1.5 text-sm font-semibold text-slate-900">
                  {stage.stage_label || stage.stage_name || stage.stage_key}
                </h3>
                <p className="mt-0.5 font-mono text-[11px] text-slate-500">
                  {stage.agent_name}
                </p>
                {stage.result_summary && (
                  <p className="mt-1 text-[11px] text-slate-600">{stage.result_summary}</p>
                )}
              </div>
              <div className="mt-3 flex items-center justify-between border-t border-slate-200/70 pt-2 text-[11px] text-slate-500">
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3 w-3" aria-hidden="true" />
                  {stage.execution_time !== undefined && stage.execution_time !== null && Number(stage.execution_time) > 0
                    ? `${Number(stage.execution_time).toFixed(2)}s`
                    : stage.duration_ms !== null && stage.duration_ms !== undefined
                      ? `${stage.duration_ms}ms`
                      : 'Pending'}
                </span>
                {stage.error && (
                  <span className="truncate font-medium text-rose-600" title={stage.error}>
                    Error
                  </span>
                )}
              </div>
            </article>
          ))}
        </div>
      </Card>

      {(pendingRecs.length > 0 || pendingCampaigns.length > 0) && (
        <Card
          title="Shop-Owner Approval Gate (Pending Items)"
          subtitle="Approve or reject AI recommendations and draft marketing campaigns before store rollout."
        >
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="space-y-2.5">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Pending Prevention Recommendations ({pendingRecs.length})
              </h4>
              {pendingRecs.length === 0 ? (
                <p className="text-xs text-slate-500">No pending prevention recommendations.</p>
              ) : (
                pendingRecs.slice(0, 6).map((rec) => (
                  <div
                    key={rec.id}
                    className="rounded-lg border border-slate-200 bg-white p-3 text-xs"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="font-semibold text-slate-900">
                          {rec.product_name} ({rec.strategy_key || rec.recommendation_type})
                        </p>
                        <p className="mt-0.5 text-slate-600">{rec.recommended_action}</p>
                      </div>
                      <div className="flex shrink-0 gap-1.5">
                        <button
                          type="button"
                          disabled={actionBusyId === `rec-${rec.id}`}
                          onClick={() => handleRecommendationApproval(rec.id, 'approved')}
                          className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2 py-1 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Approve</span>
                        </button>
                        <button
                          type="button"
                          disabled={actionBusyId === `rec-${rec.id}`}
                          onClick={() => handleRecommendationApproval(rec.id, 'rejected')}
                          className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2 py-1 font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                        >
                          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Reject</span>
                        </button>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="space-y-2.5">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Pending Draft Marketing Campaigns ({pendingCampaigns.length})
              </h4>
              {pendingCampaigns.length === 0 ? (
                <p className="text-xs text-slate-500">No pending draft marketing campaigns.</p>
              ) : (
                pendingCampaigns.slice(0, 6).map((camp) => (
                  <div
                    key={camp.id}
                    className="rounded-lg border border-slate-200 bg-white p-3 text-xs"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="font-semibold text-slate-900">{camp.title}</p>
                        <p className="mt-0.5 text-slate-600">
                          {camp.channel} · {Number(camp.discount_pct || 0).toFixed(0)}% promo · {camp.expected_uplift}
                        </p>
                      </div>
                      <div className="flex shrink-0 gap-1.5">
                        <button
                          type="button"
                          disabled={actionBusyId === `camp-${camp.id}`}
                          onClick={() => handleCampaignApproval(camp.id, 'approved')}
                          className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2 py-1 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Approve</span>
                        </button>
                        <button
                          type="button"
                          disabled={actionBusyId === `camp-${camp.id}`}
                          onClick={() => handleCampaignApproval(camp.id, 'rejected')}
                          className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2 py-1 font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                        >
                          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Reject</span>
                        </button>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </Card>
      )}

      {executionHistory.length > 0 && (
        <Card
          title="Workflow Execution Logs"
          subtitle="Persisted audit history in SQLite3 Workflow_Execution_Logs & Workflow_Stage_Logs"
        >
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 font-semibold uppercase tracking-wider text-slate-500">
                  <th className="py-2 pr-3">Run ID</th>
                  <th className="py-2 pr-3">Trigger</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Stages</th>
                  <th className="py-2 pr-3">Duration</th>
                  <th className="py-2">Started</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {executionHistory.map((run) => (
                  <tr key={run.id} className="hover:bg-slate-50">
                    <td className="py-2 pr-3 font-mono font-semibold text-slate-800">
                      #{run.id} ({run.run_uuid})
                    </td>
                    <td className="py-2 pr-3 text-slate-600">{run.trigger}</td>
                    <td className="py-2 pr-3">
                      <Badge variant={statusBadgeVariant(run.status)}>{run.status}</Badge>
                    </td>
                    <td className="py-2 pr-3 text-slate-700">
                      {run.stages_completed} ok / {run.stages_failed} failed
                    </td>
                    <td className="py-2 pr-3 text-slate-600">{run.total_duration_ms}ms</td>
                    <td className="py-2 text-slate-500">{run.started_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {loading ? (
        <div className="h-48 animate-pulse rounded-xl border border-slate-200 bg-white" />
      ) : (
        <>
          <InventoryMonitorPanel report={report} onReportUpdated={setReport} />
          <ExpiryPredictionPanel
            report={predictionReport}
            onReportUpdated={setPredictionReport}
          />
          <AlertAgentPanel
            report={alertReport}
            onReportUpdated={setAlertReport}
          />
        </>
      )}
    </div>
  );
}
