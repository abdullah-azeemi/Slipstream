import type { AnalystPlan, AnalystWarning } from '@/lib/analyst-graph'

const LABEL = 'an-mono mb-2 text-[11px] uppercase tracking-wider text-[#8a9498]'

const CATEGORIES: Record<string, string> = {
  result: 'Result',
  strategy: 'Strategy',
  tyres: 'Tyres',
  telemetry: 'Telemetry',
  what_if: 'What if',
  compare: 'Comparison',
  out_of_scope: 'Out of scope',
  unknown: 'General',
}

/** How the question was read before anything ran. */
export function PlanCard({ plan }: { plan: AnalystPlan }) {
  const race = [plan.year, plan.gp, plan.sessionType].filter(Boolean).join(' · ')
  const rows: [string, string][] = [
    ['Type', CATEGORIES[plan.category] ?? plan.category],
    ['Session', race || 'not named'],
    ['Drivers', plan.drivers.join(', ') || 'none named'],
  ]
  return (
    <section>
      <div className={LABEL}>Plan</div>
      <div className="an-plan">
        <dl className="an-facts">
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        {plan.reason && <p>{plan.reason}</p>}
      </div>
    </section>
  )
}

export function WarningList({ warnings, title = 'Warnings' }: { warnings: AnalystWarning[]; title?: string }) {
  if (warnings.length === 0) return null
  return (
    <section>
      <div className={LABEL}>
        {title} · {warnings.length}
      </div>
      <ul className="an-warnings">
        {warnings.map((w) => (
          <li key={w.seq} data-severity={w.severity}>
            <b>{w.severity === 'error' ? 'Do not rely on' : 'Check'}</b>
            <span>{w.message}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
