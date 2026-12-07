import { describe, expect, it } from 'vitest'
import { emptyRun, type AnalystStep } from './analyst-graph'
import { frameLabel, parseTraceback, stepLine, traceSummary } from './analyst-trace'

const step = (over: Partial<AnalystStep>): AnalystStep => ({
  id: 'a', round: 0, tool: 'load_laps', title: 'Laps · HAM', preview: '', state: 'done',
  durationMs: 10, summary: '', args: {}, output: '', charts: [], ...over,
})

describe('stepLine', () => {
  it('puts the title in the tense of the state and keeps what it acted on', () => {
    expect(stepLine(step({ state: 'running' }))).toEqual({ title: 'Loading laps', detail: 'HAM' })
    expect(stepLine(step({}))).toEqual({ title: 'Loaded laps', detail: 'HAM' })
    expect(stepLine(step({ state: 'error' }))).toEqual({ title: 'Failed to load laps', detail: 'HAM' })
  })

  it('uses a script comment as the detail and drops the generic "Compute"', () => {
    expect(stepLine(step({ tool: 'run_python', title: 'Compare HAM and RUS on lap 38' })).detail).toBe('Compare HAM and RUS on lap 38')
    expect(stepLine(step({ tool: 'run_python', title: 'Compute' })).detail).toBe('')
  })

  it('falls back to the tool name for a tool it does not know', () => {
    expect(stepLine(step({ tool: 'new_tool', title: 'New', state: 'error' }))).toEqual({ title: 'Failed to run new_tool', detail: '' })
  })
})

describe('traceSummary', () => {
  const steps = [step({ id: 'a' }), step({ id: 'b', state: 'error' })]
  it('reads as work in progress, then as finished, and always names failures', () => {
    expect(traceSummary({ ...emptyRun, status: 'running' })).toBe('Analysing')
    expect(traceSummary({ ...emptyRun, status: 'running', steps })).toBe('Analysing · 2 steps, 1 failed')
    expect(traceSummary({ ...emptyRun, status: 'done', steps: [steps[0]] })).toBe('Analysed in 1 step')
    expect(traceSummary({ ...emptyRun, status: 'error', steps })).toBe('Stopped after 2 steps, 1 failed')
  })
})

describe('parseTraceback', () => {
  const output = [
    'ERROR (0.4s)',
    'stderr:',
    'Traceback (most recent call last):',
    '  File "/code/run_1a2b3c4d.py", line 5, in <module>',
    "    x = laps['lap_time_ms']",
    '  File "/usr/local/lib/python3.11/site-packages/pandas/core/frame.py", line 4102, in __getitem__',
    '    indexer = self.columns.get_loc(key)',
    "KeyError: 'lap_time_ms'",
    'Hint: variables from earlier SUCCESSFUL run_python calls are available.',
  ].join('\n')

  it('finds the exception line and marks the script frame as our own', () => {
    const err = parseTraceback(output)
    expect(err?.message).toBe("KeyError: 'lap_time_ms'")
    expect(err?.frames.map((f) => f.own)).toEqual([true, false])
    expect(err?.frames.map(frameLabel)).toEqual(['script line 5', '__getitem__ in frame.py:4102'])
  })

  it('returns null for a failure without a traceback', () => {
    expect(parseTraceback('no lap data for that session/driver')).toBeNull()
    expect(parseTraceback('ERROR (30s)\nstderr:\ntimed out after 30s')).toBeNull()
  })
})
