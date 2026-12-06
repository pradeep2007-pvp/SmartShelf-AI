import { ShieldCheck, Sparkles, TrendingUp } from 'lucide-react';
import Logo from '../common/Logo';

const HIGHLIGHTS = [
  {
    icon: ShieldCheck,
    title: '4-Tier Expiry Risk Scoring',
    description: 'Instant red, orange, yellow, and green shelf alerts across every aisle.',
  },
  {
    icon: Sparkles,
    title: 'Agentic Markdown Actions',
    description: 'Automated spoilage mitigation and dynamic price recommendations.',
  },
  {
    icon: TrendingUp,
    title: 'Real-Time Margin Protection',
    description: 'Track stock health, low-inventory thresholds, and recovered revenue.',
  },
];

/**
 * Responsive SaaS authentication shell with desktop product panel and centered form card.
 */
export default function AuthLayout({ title, subtitle, footer, children }) {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 lg:grid lg:grid-cols-12">
      <aside className="hidden flex-col justify-between border-r border-slate-200 bg-slate-900 p-10 text-white lg:col-span-5 lg:flex">
        <div>
          <div className="inline-flex rounded-xl bg-white/10 p-3 backdrop-blur-xs">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500 text-white">
                <svg
                  viewBox="0 0 24 24"
                  className="h-5 w-5"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="M4 7h16" />
                  <path d="M4 13h16" />
                  <path d="M6 7V4h12v3" />
                  <path d="M7 13v6h10v-6" />
                </svg>
              </div>
              <div>
                <p className="text-sm font-bold tracking-tight">SmartShelf AI</p>
                <p className="text-xs text-slate-300">
                  Product Expiry Monitoring
                </p>
              </div>
            </div>
          </div>

          <h1 className="mt-10 text-3xl font-bold tracking-tight text-white">
            Prevent spoilage before it hits your margins.
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-slate-300">
            Autonomous shelf-life monitoring, low-stock detection, and AI-driven
            clearance workflows built for modern retail operations.
          </p>

          <ul className="mt-8 space-y-5">
            {HIGHLIGHTS.map(({ icon: Icon, title: itemTitle, description }) => (
              <li key={itemTitle} className="flex items-start gap-3.5">
                <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-400/20">
                  <Icon className="h-4 w-4" aria-hidden="true" />
                </span>
                <div>
                  <p className="text-sm font-semibold text-white">
                    {itemTitle}
                  </p>
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-400">
                    {description}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <p className="text-xs text-slate-400">
          Frontend UI preview · Server-side auth &amp; token verification connect on Day 2.
        </p>
      </aside>

      <main className="flex min-h-screen flex-col items-center justify-center px-4 py-10 sm:px-6 lg:col-span-7">
        <div className="mb-6 lg:hidden">
          <Logo />
        </div>

        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-xs sm:p-8">
          <header className="mb-6">
            <h2 className="text-2xl font-bold tracking-tight text-slate-900">
              {title}
            </h2>
            {subtitle && (
              <p className="mt-1.5 text-sm text-slate-500">{subtitle}</p>
            )}
          </header>

          {children}

          {footer && (
            <footer className="mt-6 border-t border-slate-100 pt-5 text-center text-sm text-slate-600">
              {footer}
            </footer>
          )}
        </div>

        <p className="mt-4 max-w-md text-center text-xs text-slate-500">
          Note: Frontend authentication interface only. Do not use real production
          passwords until Day 2 backend authentication is connected.
        </p>
      </main>
    </div>
  );
}
