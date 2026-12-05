import Badge from '../components/common/Badge';
import Card from '../components/common/Card';

const AGENT_PIPELINE_STAGES = [
  {
    stage: '1. Shelf Telemetry Ingestion',
    description:
      'Collects SKU batch dates, stock levels, and storage zone temperatures.',
    status: 'Ready',
  },
  {
    stage: '2. Risk & Velocity Scoring',
    description:
      'Estimates sell-through likelihood before expiration using historical demand.',
    status: 'Ready',
  },
  {
    stage: '3. Autonomous Mitigation Planner',
    description:
      'Recommends FIFO rotation, dynamic markdowns, or removal alerts to store staff.',
    status: 'Ready',
  },
];

/**
 * Displays the multi-step agentic reasoning pipeline planned for SmartShelf AI.
 */
export default function AgentInsightsPage() {
  return (
    <Card
      title="Agentic Reasoning Architecture"
      subtitle="Modular decision pipeline ready for backend AI integration"
    >
      <div className="grid gap-4 md:grid-cols-3">
        {AGENT_PIPELINE_STAGES.map((item) => (
          <article
            key={item.stage}
            className="flex flex-col justify-between rounded-lg border border-slate-200 bg-slate-50 p-4"
          >
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                {item.stage}
              </h3>
              <p className="mt-2 text-sm text-slate-600">{item.description}</p>
            </div>
            <div className="mt-4">
              <Badge variant="info">{item.status}</Badge>
            </div>
          </article>
        ))}
      </div>
    </Card>
  );
}
