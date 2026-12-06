import { useState } from 'react';
import { Check, Sparkles } from 'lucide-react';
import { apiRequest, IS_API_CONNECTED } from '../../services/apiClient.js';
import Badge from '../common/Badge';
import Card from '../common/Card';

/**
 * AI recommendations panel with SQLite3 approval persistence when connected.
 */
export default function AiRecommendationsSection({ recommendations = [] }) {
  const [appliedOverrides, setAppliedOverrides] = useState({});
  const [savingId, setSavingId] = useState(null);

  async function toggleApply(rec) {
    const currentlyApproved =
      appliedOverrides[rec.id] !== undefined
        ? appliedOverrides[rec.id]
        : rec.approvalStatus === 'approved';
    const nextApproved = !currentlyApproved;

    if (IS_API_CONNECTED) {
      setSavingId(rec.id);
      try {
        await apiRequest(`/api/recommendations/${encodeURIComponent(rec.id)}/approval`, {
          method: 'PATCH',
          body: JSON.stringify({
            approval_status: nextApproved ? 'approved' : 'pending',
          }),
        });
        setAppliedOverrides((prev) => ({ ...prev, [rec.id]: nextApproved }));
      } catch {
        // Keep previous state on API failure
      } finally {
        setSavingId(null);
      }
      return;
    }

    setAppliedOverrides((prev) => ({ ...prev, [rec.id]: nextApproved }));
  }

  return (
    <Card
      title="AI Recommendations"
      subtitle="Agentic mitigation actions to minimize spoilage & recover margin"
      action={
        <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 ring-1 ring-indigo-600/20">
          <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Agentic AI</span>
        </span>
      }
    >
      {recommendations.length === 0 ? (
        <p className="py-6 text-center text-sm text-slate-500">
          No AI recommendations recorded yet.
        </p>
      ) : (
        <ul className="space-y-3">
          {recommendations.map((rec) => {
            const isApplied =
              appliedOverrides[rec.id] !== undefined
                ? appliedOverrides[rec.id]
                : rec.approvalStatus === 'approved';

            return (
              <li
                key={rec.id}
                className="rounded-xl border border-slate-200/90 bg-white p-3.5 shadow-2xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Badge variant={rec.risk} dot>
                      {rec.sku}
                    </Badge>
                    <p className="text-sm font-semibold text-slate-900">
                      {rec.productName}
                    </p>
                  </div>
                  <span className="text-xs font-semibold text-emerald-700">
                    {rec.impact} · {rec.confidence} conf.
                  </span>
                </div>

                <p className="mt-2 text-sm font-medium text-slate-800">
                  {rec.action}
                </p>
                <p className="mt-1 text-xs text-slate-500">{rec.rationale}</p>

                <div className="mt-3 flex justify-end">
                  <button
                    type="button"
                    disabled={savingId === rec.id}
                    onClick={() => toggleApply(rec)}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors disabled:opacity-60 ${
                      isApplied
                        ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/20'
                        : 'bg-slate-900 text-white hover:bg-slate-800'
                    }`}
                  >
                    {isApplied && <Check className="h-3.5 w-3.5" aria-hidden="true" />}
                    <span>{isApplied ? 'Action Approved' : 'Approve Action'}</span>
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
