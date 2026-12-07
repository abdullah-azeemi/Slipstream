'use client'

import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import './analyst.css'
import type { AnalystRunState } from '@/lib/analyst-graph'
import EChart from './EChart'
import ReasoningTrace from './ReasoningTrace'
import { PlanCard, WarningList } from './RunNotes'
import StepInspector from './StepInspector'

export default function AnswerPanel({
  run,
  selectedId,
  onSelect,
}: {
  run: AnalystRunState
  selectedId: string | null
  onSelect: (id: string | null) => void
}) {
  const selected = run.steps.find((s) => s.id === selectedId) ?? null
  if (selected) return <StepInspector run={run} step={selected} onClose={() => onSelect(null)} />

  return (
    <div className="flex h-full flex-col gap-5 overflow-y-auto p-5">
      {run.status === 'error' && (
        <div className="rounded border border-[#e5b5af] bg-[#fbeeec] p-3 text-sm text-[#8a3b32]">{run.error ?? 'The analysis failed.'}</div>
      )}

      {run.plan && <PlanCard plan={run.plan} />}
      <WarningList warnings={run.warnings} />

      {run.question == null ? (
        <p className="text-sm text-[#8a9498]">Ask a question and the agent&apos;s steps appear here.</p>
      ) : (
        <ReasoningTrace run={run} onInspect={onSelect} />
      )}

      {run.answer && (
        <section>
          <div className="an-mono mb-2 text-[11px] uppercase tracking-wider text-[#8a9498]">Answer</div>
          <div className="an-prose">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{run.answer}</ReactMarkdown>
          </div>
          {run.charts.map((c, i) => (
            <figure key={`${c.callId}-${i}`} className="mt-4 rounded border border-[#e3e6e3] bg-white p-3">
              <figcaption className="an-mono mb-1 text-[11px] uppercase tracking-wider text-[#8a9498]">{c.title}</figcaption>
              <EChart option={c.option} height={260} />
            </figure>
          ))}
        </section>
      )}
    </div>
  )
}
