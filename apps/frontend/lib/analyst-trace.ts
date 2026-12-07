import type { AnalystRunState, AnalystStep } from './analyst-graph'

/** How a tool reads while it runs, once it is done, and after "Failed to". */
const PHRASES: Record<string, [running: string, done: string, failed: string]> = {
  find_sessions: ['Searching sessions', 'Found sessions', 'find sessions'],
  race_summary: ['Reading the race', 'Read the race', 'read the race'],
  load_laps: ['Loading laps', 'Loaded laps', 'load laps'],
  load_telemetry: ['Loading telemetry', 'Loaded telemetry', 'load telemetry'],
  load_context: ['Loading race context', 'Loaded race context', 'load race context'],
  run_python: ['Running Python', 'Ran Python', 'run Python'],
}

export interface TraceLine {
  /** The action in the tense of the step's state: the only place a screen reader learns it. */
  title: string
  /** What it acted on: a driver, a session, or the script's own comment. */
  detail: string
}

/** The part of a tool title after "·" ("Laps · HAM" gives "HAM"); a script's comment line as is. */
function detailOf(step: AnalystStep): string {
  const title = step.title.trim()
  if (step.tool === 'run_python') return title === 'Compute' ? '' : title
  const dot = title.indexOf('·')
  return dot < 0 ? '' : title.slice(dot + 1).trim()
}

export function stepLine(step: AnalystStep): TraceLine {
  const [running, done, failed] = PHRASES[step.tool] ?? [`Running ${step.tool}`, `Ran ${step.tool}`, `run ${step.tool}`]
  const title = step.state === 'running' ? running : step.state === 'error' ? `Failed to ${failed}` : done
  return { title, detail: detailOf(step) }
}

/** The one line the steps fold under: "Analysing", "Analysed in 6 steps, 1 failed". */
export function traceSummary(run: AnalystRunState): string {
  const n = run.steps.length
  const failed = run.steps.filter((s) => s.state === 'error').length
  const steps = `${n} step${n === 1 ? '' : 's'}`
  const failures = failed ? `, ${failed} failed` : ''
  if (run.status === 'error') return `Stopped after ${steps}${failures}`
  if (run.status === 'done') return `Analysed in ${steps}${failures}`
  return n ? `Analysing · ${steps}${failures}` : 'Analysing'
}

export interface StackFrame {
  file: string
  line: number
  fn: string
  /** The model's own script, as opposed to pandas, numpy or the Python library. */
  own: boolean
}

export interface PythonError {
  /** The last line of the traceback: "KeyError: 'lap_time_ms'". */
  message: string
  frames: StackFrame[]
}

const FRAME = /^\s*File "([^"]+)", line (\d+), in (.+)$/

/** Our scripts run as /code/run_<id>.py; anything else is a library frame. */
function isOwn(file: string): boolean {
  return /\/code\/run_[0-9a-f]+\.py$/.test(file) || file === '<string>'
}

/** The Python traceback inside a failed run_python output, or null when there is none. */
export function parseTraceback(output: string): PythonError | null {
  const lines = output.split('\n')
  const start = lines.findIndex((l) => l.startsWith('Traceback (most recent call last)'))
  if (start < 0) return null
  const frames: StackFrame[] = []
  let message = ''
  for (const line of lines.slice(start + 1)) {
    const frame = FRAME.exec(line)
    if (frame) {
      frames.push({ file: frame[1], line: Number(frame[2]), fn: frame[3].trim(), own: isOwn(frame[1]) })
    } else if (line.trim() && !line.startsWith(' ') && !line.startsWith('Hint:')) {
      message = line.trim() // the exception line is the last unindented one before the hints
    } else if (line.startsWith('Hint:')) {
      break
    }
  }
  return message ? { message, frames } : null
}

/** A frame as people read it: "script line 5", "stint_pace, script line 12", "__getitem__ in frame.py:4102". */
export function frameLabel(frame: StackFrame): string {
  if (frame.own) return frame.fn === '<module>' ? `script line ${frame.line}` : `${frame.fn}, script line ${frame.line}`
  return `${frame.fn} in ${frame.file.split('/').pop()}:${frame.line}`
}
