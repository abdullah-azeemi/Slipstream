'use client'

import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import './analyst.css'
import {
  callForStep,
  emptyStepsNote,
  isPreloaded,
  modelTotals,
  roundSizes,
  thoughtsByRound,
  warningsForStep,
  type AnalystRunState,
  type AnalystStep,
} from '@/lib/analyst-graph'
import EChart from './EChart'
import { PlanCard, WarningList } from './RunNotes'
import StepInspector from './StepInspector'

function StateDot({ state }: { state: AnalystStep['state'] }) {
  const color = state === 'running' ? '#3d7f8a' : state === 'error' ? '#c4574c' : '#4c9a6a'
  return <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${state === 'running' ? 'animate-pulse' : ''}`} style={{ background: color }} />
}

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
  const byRound = thoughtsByRound(run)
  const rounds = [...new Set(run.steps.map((s) => s.round))].sort((a, b) => a - b)
  const sizes = roundSizes(run)
  const totals = modelTotals(run)
  // rounds that code filled are not model turns, so they are not numbered
  const modelRounds = rounds.filter((r) => !run.steps.some((s) => s.round === r && isPreloaded(s)))

  function turnLabel(round: number): string {
    const turn = modelRounds.indexOf(round)
    if (turn < 0) return 'Loaded by code'
    const call = callForStep(run, run.steps.find((s) => s.round === round)?.id ?? '')
    const cost = call ? ` · ${(call.durationMs / 1000).toFixed(1)} s · $${call.costUsd.toFixed(5)}` : ''
    return `Turn ${turn + 1}${cost}`
  }

  if (selected) return <StepInspector run={run} step={selected} onClose={() => onSelect(null)} />

  return (
    <div className="flex h-full flex-col gap-5 overflow-y-auto p-5">
      {run.status === 'error' && (
        <div className="rounded border border-[#e5b5af] bg-[#fbeeec] p-3 text-sm text-[#8a3b32]">{run.error ?? 'The analysis failed.'}</div>
      )}

      {run.plan && <PlanCard plan={run.plan} />}
      <WarningList warnings={run.warnings} />

      <section>
        <div className="an-mono mb-2 flex items-center justify-between text-[11px] uppercase tracking-wider text-[#8a9498]">
          <span>Reasoning</span>
          <span>
            {run.steps.length} step{run.steps.length === 1 ? '' : 's'}
            {totals.calls > 0 ? ` · ${totals.calls} model call${totals.calls === 1 ? '' : 's'}` : ''}
            {run.status === 'done' ? ` · $${run.costUsd.toFixed(4)}` : ''}
          </span>
        </div>
        {run.steps.length === 0 && <p className="text-sm text-[#8a9498]">{emptyStepsNote(run)}</p>}
        <ol className="space-y-2">
          {rounds.map((round) => (
            <li key={round} className="space-y-1.5">
              <div className="an-mono text-[10px] uppercase tracking-wider text-[#a3adb0]">
                {turnLabel(round)}
                {(sizes.get(round) ?? 1) > 1 ? ` · ${sizes.get(round)} in parallel` : ''}
              </div>
              {(byRound.get(round) ?? []).map((t) => (
                <p key={t.seq} className="border-l-2 border-[#6c9aa3] pl-2.5 text-[13px] leading-snug text-[#2c4a52]">{t.text}</p>
              ))}
              {run.steps.filter((s) => s.round === round).map((s) => (
                <button
                  key={s.id}
                  onClick={() => onSelect(s.id)}
                  className="an-mono flex w-full items-center gap-2 rounded border border-[#e3e6e3] bg-white px-2.5 py-1.5 text-left text-[12px] hover:border-[#b9c4c6]"
                >
                  <StateDot state={s.state} />
                  <span className="font-semibold text-[#1f2a2e]">{s.tool}</span>
                  <span className="truncate text-[#8a9498]">{s.title}</span>
                  {warningsForStep(run, s.id).length > 0 && (
                    <span className="an-badge">⚠ {warningsForStep(run, s.id).length}</span>
                  )}
                </button>
              ))}
            </li>
          ))}
        </ol>
      </section>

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
