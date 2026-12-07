'use client'

import { useEffect, useState } from 'react'
import { ChevronRight, CircleCheck, CircleX, LoaderCircle } from 'lucide-react'
import './analyst.css'
import {
  callForStep,
  emptyStepsNote,
  isPreloaded,
  modelTotals,
  outputExcerpt,
  roundSizes,
  thoughtsByRound,
  warningsForStep,
  type AnalystRunState,
  type AnalystStep,
} from '@/lib/analyst-graph'
import { frameLabel, parseTraceback, stepLine, traceSummary, type PythonError } from '@/lib/analyst-trace'

type State = 'running' | 'done' | 'error'

const seconds = (ms: number) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`)

function StateIcon({ state }: { state: State }) {
  if (state === 'running') return <LoaderCircle className="an-tr-icon an-tr-spin" size={14} aria-hidden />
  if (state === 'error') return <CircleX className="an-tr-icon" size={14} aria-hidden />
  return <CircleCheck className="an-tr-icon" size={14} aria-hidden />
}

/** A failed script as one red line's content: the error first, our own frames, then the library's folded. */
function StackTrace({ error }: { error: PythonError }) {
  const own = error.frames.filter((f) => f.own)
  const library = error.frames.filter((f) => !f.own)
  return (
    <div className="an-tr-stack">
      <p className="an-tr-stack-msg">{error.message}</p>
      {own.length > 0 && (
        <ul>
          {own.map((f, i) => (
            <li key={i}>{frameLabel(f)}</li>
          ))}
        </ul>
      )}
      {library.length > 0 && (
        <details className="an-tr-frames">
          <summary>
            {library.length} library frame{library.length === 1 ? '' : 's'}
          </summary>
          <ul>
            {library.map((f, i) => (
              <li key={i}>{frameLabel(f)}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}

function Step({ run, step, onInspect }: { run: AnalystRunState; step: AnalystStep; onInspect: (id: string) => void }) {
  const line = stepLine(step)
  const traceback = step.state === 'error' ? parseTraceback(step.output) : null
  const detail = traceback?.message ?? line.detail
  const warnings = warningsForStep(run, step.id).length
  const head = (
    <>
      <StateIcon state={step.state} />
      <span className="an-tr-title">{line.title}</span>
      {detail && <span className="an-tr-detail">{detail}</span>}
      {warnings > 0 && <span className="an-badge">⚠ {warnings}</span>}
    </>
  )
  const duration = step.durationMs != null && !isPreloaded(step) ? seconds(step.durationMs) : ''

  // nothing to open while it runs, so it stays a plain line until its output arrives
  if (step.state === 'running') {
    return (
      <li className="an-tr-line" data-state="running">
        {head}
      </li>
    )
  }
  return (
    <li>
      <details className="an-tr-step">
        <summary className="an-tr-line" data-state={step.state}>
          {head}
          <span className="an-tr-end">
            {duration && <span className="an-tr-meta">{duration}</span>}
            <ChevronRight className="an-tr-chevron" size={14} aria-hidden />
          </span>
        </summary>
        <div className="an-tr-body">
          {traceback ? <StackTrace error={traceback} /> : <pre className="an-tr-out">{outputExcerpt(step, 10) || 'no output'}</pre>}
          <button type="button" className="an-tr-inspect" onClick={() => onInspect(step.id)}>
            Inspect step →
          </button>
        </div>
      </details>
    </li>
  )
}

/** The agent's steps folded under one line that reads "Analysing" while they run. */
export default function ReasoningTrace({ run, onInspect }: { run: AnalystRunState; onInspect: (id: string) => void }) {
  // open while it works, folded once the answer is in, unless the reader chose
  const [chosen, setChosen] = useState<boolean | null>(null)
  const fresh = run.steps.length === 0 // a new question or a replay starting over
  useEffect(() => {
    if (fresh) setChosen(null)
  }, [fresh, run.question])
  const open = chosen ?? run.status === 'running'

  const totals = modelTotals(run)
  const byRound = thoughtsByRound(run)
  const sizes = roundSizes(run)
  const rounds = [...new Set(run.steps.map((s) => s.round))].sort((a, b) => a - b)
  // rounds that code filled are not model turns, so they are not numbered
  const modelRounds = rounds.filter((r) => !run.steps.some((s) => s.round === r && isPreloaded(s)))
  const failed = run.steps.some((s) => s.state === 'error')
  const state: State = run.status === 'running' ? 'running' : run.status === 'error' || failed ? 'error' : 'done'

  function turnLabel(round: number): string {
    const turn = modelRounds.indexOf(round)
    const parallel = (sizes.get(round) ?? 1) > 1 ? ` · ${sizes.get(round)} in parallel` : ''
    if (turn < 0) return `Loaded by code${parallel}`
    const call = callForStep(run, run.steps.find((s) => s.round === round)?.id ?? '')
    // a replayed or scripted call has no time or cost, so neither is shown
    const time = call && call.durationMs > 0 ? ` · ${seconds(call.durationMs)}` : ''
    const cost = call && call.costUsd > 0 ? `${time} · $${call.costUsd.toFixed(5)}` : time
    return `Turn ${turn + 1}${cost}${parallel}`
  }

  if (run.steps.length === 0) {
    return (
      <section className="an-trace">
        <div className="an-tr-line an-tr-summary" data-state={run.status === 'running' ? 'running' : 'done'}>
          {run.status === 'running' && <StateIcon state="running" />}
          <span className="an-tr-title">{run.status === 'running' ? 'Analysing' : 'No steps'}</span>
        </div>
        <p className="an-tr-note">{emptyStepsNote(run)}</p>
      </section>
    )
  }

  return (
    <section className="an-trace">
      <details
        open={open}
        onToggle={(e) => {
          // the event also fires when `open` changes the element, so only a different state is the reader's choice
          const now = (e.currentTarget as HTMLDetailsElement).open
          if (now !== open) setChosen(now)
        }}
      >
        <summary className="an-tr-line an-tr-summary" data-state={state}>
          <StateIcon state={state} />
          <span className="an-tr-title">{traceSummary(run)}</span>
          <span className="an-tr-end">
            <span className="an-tr-meta">
              {totals.calls > 0 ? `${totals.calls} model call${totals.calls === 1 ? '' : 's'}` : ''}
              {run.status === 'done' && run.costUsd > 0 ? ` · $${run.costUsd.toFixed(4)}` : ''}
            </span>
            <ChevronRight className="an-tr-chevron" size={14} aria-hidden />
          </span>
        </summary>
        <div className="an-tr-rounds">
          {rounds.map((round) => (
            <div key={round} className="an-tr-round">
              <div className="an-tr-turn">{turnLabel(round)}</div>
              {(byRound.get(round) ?? []).map((t) => (
                <p key={t.seq} className="an-tr-thought">{t.text}</p>
              ))}
              <ul>
                {run.steps
                  .filter((s) => s.round === round)
                  .map((s) => (
                    <Step key={s.id} run={run} step={s} onInspect={onInspect} />
                  ))}
              </ul>
            </div>
          ))}
        </div>
      </details>
    </section>
  )
}
