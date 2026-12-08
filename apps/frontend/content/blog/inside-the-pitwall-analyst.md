---
title: Inside the Pitwall analyst. Code picks the path, the model picks the steps.
summary: How our F1 agent is built, from the first model call to the graph on screen. Where code decides and where the model does, why the agent writes its own Python, how a sandbox keeps that safe, how every number gets checked, and how a run becomes a live DAG and a readable trace.
date: 2026-12-08
tag: Build notes
kicker: BUILDING PITWALL 02 / HOW THE AGENT WORKS
emphasis: Code picks the path, the model picks the steps.
image: /blog/analyst/analyst-share.jpg
---

Ask Pitwall "On lap 38 of the 2026 Singapore Grand Prix, compare Hamilton and Russell" and you get a table: Hamilton P3 on Softs that were 23 laps old, 97.221 s; Russell P7 on 38-lap-old Mediums, 99.400 s. Beside the answer is a graph of every step the agent took to get there, and a list you can open to read each step's output.

![The analyst demo after a finished run: the run graph on the left, the answer and its chart on the right](/blog/analyst/analyst-done.webp)

*The [sample run](/analyst/demo). The numbers are computed from stored lap data in the sandbox; the model's narration in this replay is scripted.*

The [previous post](/blog/rebuilding-the-pitwall-agent-as-an-analyst) covered why we rebuilt the agent and how its answers scored. This one covers how it works: the pipeline, the loop, the tools, the sandbox, the checks, and the interface. It also covers the decisions behind each part and the options we turned down.

While building it we read *Build an AI Agent (From Scratch)* by Jungjun Hur and Younghee Song (Manning, early access). Several of its ideas gave us names for things we had arrived at by trial and error, so we use them here and say where each one comes from.

## What we mean by an agent

The book's working definition is short: an agent is an LLM, some tools, and a loop. The model looks at its context and decides whether it needs a tool. Code runs the tool and puts the result back into the context. The model decides again, and the loop ends when the model decides it has enough.

The loop is there because nobody knows in advance how many steps a question needs. "Who won?" takes one look at the results. "Was Hamilton's long stint limited by tyre wear?" means loading laps, removing out-laps and safety-car laps, taking out the fuel effect, fitting a line per stint and checking the fit. You cannot write that sequence for every question someone might ask.

The book also lays out a ladder of how much control the model has. The rungs run from plain code, through a single LLM call, a chain of calls and a router, to tool calls, a multi-step loop, and at the top, the model writing its own tools. Lower rungs are predictable and cheap. Higher rungs handle unexpected questions, and cost more, take longer and fail in more ways.

Our first agent sat at the router rung. A model sorted each question into one of fourteen fixed recipes, and code ran the recipe. It was fast and predictable, and it refused seven of ten simple questions because they did not fit a recipe. The analyst sits at the top rung: its main tool runs Python that the model writes. It does not live at the top for everything, though, and that turned out to be the most important design decision.

## Code picks the path

A point the book makes about production systems matched our experience: most good systems mix both. A workflow, where the developer fixes the sequence, provides the structure. An agent runs inside one stage of it, where flexibility is worth the cost. The question to ask is not "workflow or agent" but which stage needs the agent.

In Pitwall, code decides the outer path and the model decides only inside each stage:

![Flow of a question: prepare, facts, then either a one-call answer or preload, agent loop and number check, ending in an answer and an event stream](/blog/analyst/pipeline.svg)

*Teal boxes are model calls; white boxes are code. The dashed arrow is the fallback when the facts are not enough.*

The outer function is ordinary Python. This is `run_workflow` with logging and tracing removed:

```python
def run_workflow(question, *, llm, toolbox, emit=None, history=None, **agent_options):
    # A follow-up ("and Russell?") cannot be read on its own: the agent has the chat.
    if history:
        return run_analyst(question, llm=llm, toolbox=toolbox, history=history, ...)

    plan = prepare(question, traced)                      # 1: one small model call
    facts = gather_facts(plan, toolbox, preload=False)    # 2: code only
    if facts.missing:
        return finish(facts.missing, refused=True)        # no agent for data we do not hold
    if _one_call_may_do(question, plan):
        answer = _answer_from_facts(question, plan, facts, toolbox, traced)  # 3a
        if answer is not None:
            return finish(answer)

    calls = preload_calls(plan, facts.session, toolbox)   # 3b: loaders, in parallel
    warnings = race_warnings(plan, facts.session, toolbox)
    return run_analyst(                                   # 4 and 5
        question, llm=llm, toolbox=toolbox, preloaded=calls,
        guidance=agent_guidance(plan.category, calls, warnings), ...
    )
```

*From `apps/backend/src/backend/analyst/workflow.py`, shortened.*

### 1. prepare: read the question once, cheaply

The first call turns the question into a `Plan`. It uses a short prompt, no tool schemas and a JSON reply, so it costs a fraction of an agent turn:

```python
@dataclass(frozen=True)
class Plan:
    category: Category        # result, strategy, tyres, telemetry, what_if, compare, ...
    year: int | None = None
    gp: str | None = None     # "Singapore"
    session_type: str | None = None
    drivers: tuple[str, ...] = ()
    reason: str = ""
```

Two rules make this step safe to depend on. First, the prompt tells the model not to judge whether data exists. Code checks that afterwards, and models are bad at knowing what is in our database. Second, `prepare` never raises. A reply that is not JSON or has an unknown category becomes `Plan("unknown")`, and each malformed field becomes empty rather than an error. The worst a bad reply can do is send the question down the longer path.

### 2. facts: check before spending a model turn

With a race and a session named, code looks the session up and counts its laps and telemetry. If the data is not there, the run ends with a refusal that says what is missing. No agent turn is spent finding that out, and the model never gets the chance to fill the gap with numbers from memory.

### 3a. One call for the simple questions

Many real questions are lookups: who won, when someone pitted, two drivers on one lap. For these, code builds a race digest of the facts that matter, and one model call answers from it. The prompt gives the model an exit. If the facts do not contain the answer, it replies `NEED_AGENT` and nothing else. The answer also has to pass the number check described below. If either fails, the run falls through to the agent with no harm done beyond one cheap call.

### 3b. Preload what the agent would ask for first

For everything else, the first two or three turns of almost every run looked the same: find the session, then load the race summary, the laps and the context. So code now makes those calls itself, in parallel, before the model starts. The trick is how the model hears about it. The calls go into the conversation as if the model had made them:

```python
def _preload_messages(calls: list[PreCall]) -> list[dict]:
    """Calls that code already made, shown to the model as if it had made them."""
    asked = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": f"pre-{n}", "type": "function",
             "function": {"name": c.tool, "arguments": json.dumps(c.args)}}
            for n, c in enumerate(calls)
        ],
    }
    results = [
        {"role": "tool", "tool_call_id": f"pre-{n}", "content": c.output.text}
        for n, c in enumerate(calls)
    ]
    return [asked, *results]
```

*From `loop.py`.*

Shown as tool calls, the results sit exactly where the model expects the results of its own calls, in the same format. A line of guidance adds that these calls have already run and should not be repeated. A failed preload can still be retried.

## Inside the loop

The loop itself is short. The model gets the messages and the tool schemas, and either calls tools or writes an answer:

```python
while (
    answer is None
    and rounds < max_steps
    # keep room for this call and a closing one; calls grow as context grows
    and cost + 2 * last_call_cost < max_cost_usd
    and time.perf_counter() - started < max_runtime_s
):
    reply = ask(TOOL_SCHEMAS)
    messages.append(_assistant_message(reply))
    if not reply.tool_calls:
        answer = reply.content.strip() or None
        continue
    # ... run the calls, append one tool message per call, rounds += 1
```

*From `run_analyst` in `loop.py`, shortened.*

Each run has three budgets: 10 turns, $0.03 and 150 seconds, with `gpt-4o-mini` as the default model. The cost condition leaves room for one more call and a closing one, because each call costs more than the last as the context grows. When a budget runs out, a final call without tools asks the model to write up what it has. If even that produces nothing, the run shows the last results it computed, labelled "Analysis incomplete", rather than an empty box.

### Seven tools, and one of them is Python

| Tool | What it does |
|---|---|
| `find_sessions` | Lists stored sessions with their lap and telemetry coverage |
| `race_summary` | One line per driver: final order, stops, pit loss, median clean lap, traffic |
| `load_laps` | Stages lap times for a session or driver into the run's `/data` folder |
| `load_telemetry` | Stages one lap of speed, brake, gear, DRS and position samples |
| `load_context` | Stages results, weather and race-control events |
| `run_python` | Runs a script in the sandbox and returns its output and charts |
| `final_answer` | Ends the run with Markdown, or a refusal when the data cannot answer |

The loaders do not return data to the model. They write files into the run's workspace and return a short description: row counts, column names, the values each text column takes and where values are missing. The model then reads the files from Python. That keeps thousands of rows out of the context, and the descriptions are what let it find, for example, that safety cars live in the `category` column and not in `flag`.

The book calls the top of its ladder "tool creation": the agent writes code for something no existing tool does. That is what `run_python` is. The alternative was a tool for each analysis: degradation, pit loss, gaps, g-forces. Each new kind of question would have meant a new tool. With Python, the model can compare any two laps, filter any way, and combine methods.

What it should not do is re-invent the methods we have already tested. So the sandbox ships a small library, `f1lab`, and the system prompt lists it: `clean_laps`, `fuel_correct`, `fit_degradation`, `pit_losses`, `lateral_peak`, and report helpers that run a whole analysis. The model writes the glue; the physics stays in code that has tests.

### Running loaders together

When the model asks for several tools in one turn, they are independent by construction: the model issued them without seeing each other's results. So the loaders run in a thread pool. Scripts do not, for a reason the sandbox section explains:

```python
# Independent loaders run together. run_python shares replayed state, so
# it runs afterwards, one at a time.
loaders = [item for item in pending if item[0].name != "run_python"]
scripts = [item for item in pending if item[0].name == "run_python"]
if len(loaders) > 1:
    with ThreadPoolExecutor(max_workers=min(4, len(loaders))) as pool:
        results.update(pool.map(run_one, loaders))
else:
    results.update(run_one(item) for item in loaders)
results.update(run_one(item) for item in scripts)
```

## The sandbox

A model writing code that runs on our server needs a hard boundary. The rule we settled on: the script can read the data the loaders staged and nothing else. No shell, no network, no secrets and no database.

There are two runners behind one interface. On any machine with Docker, each run gets a container. Our API runs on a Fly machine, where Docker is not available, so the second runner uses Linux namespaces directly:

- a new network namespace, so there is no network at all
- new process and `/proc` namespaces, so the script cannot see the API process or read its environment
- user and group 65534 with no extra groups and `no_new_privs`
- an empty environment, so no API keys or database URL are inherited
- limits on memory (1.5 GB), process count, CPU time and file size, and a 20-second timeout

It is weaker than a container: the filesystem is the host's, read-only for that user. The design accepts that because the only things worth reading are public race data. The database module of `f1lab` is left out of the sandbox copy, so a script cannot even import the database code.

### State without a long-lived process

Analysts work like a notebook: load in one cell, compute in the next. Models expect the same, and they reuse variables from earlier scripts. A process that lives across the whole run would give that for free, but it would also hold memory between turns and keep the variables of scripts that failed halfway.

Instead each script runs in a fresh process, and the earlier successful scripts are replayed first with their output silenced:

```python
_REPLAY = """import contextlib as _cx, io as _io, pitwall as _pw
_pw._state["suppress"] = True
with _cx.redirect_stdout(_io.StringIO()):
    for _src in {sources!r}:
        try:
            exec(compile(_src, "<earlier step>", "exec"), globals())
        except Exception:
            pass
_pw._state["suppress"] = False
"""
```

*From `tools.py`. Only scripts that succeeded are added to the history.*

A script that raised an error is forgotten, so the model has to fix it and send it again in full, and the system prompt says so. The cost is that every script repeats the work of those before it, which grows with the length of the run. It is also why scripts in one turn run one at a time: each depends on the history the one before it may extend.

When a script fails, the output gets plain-language hints for the mistakes models make most often: reading files with `pd.read_json` instead of the helpers, importing matplotlib, or using a variable from a script that failed.

## Context engineering

The book argues that most agent failures come from missing information, not from a weak model, and calls the discipline of fixing that *context engineering*. It groups the techniques into five strategies: **generate** context with the model (plans, reflection), **retrieve** it from outside, **write** it to storage outside the context, **reduce** it, and **isolate** work in separate environments. It also points to research showing that models get worse as the context gets longer, an effect sometimes called context rot. So more context is not automatically better.

Laid against those five, this is what the analyst does, and what it does not:

| Strategy | In the analyst | Not yet |
|---|---|---|
| Generate | `prepare` writes the Plan; the model writes a one-line reason with each call | No separate planning or self-review step |
| Retrieve | Loaders, `race_summary`, code-checked facts, preloading | No search over past runs |
| Write | Data staged as files; successful scripts kept and replayed | Chat memory is the last 3 turns, 1,500 characters each |
| Reduce | Loaders return profiles, not rows; a digest for one-call answers; output clipped to fixed sizes | Long runs are not summarised |
| Isolate | The sandbox; `prepare` and the one-call answer each get their own short context | One agent does everything |

Three details from that table made the biggest difference in practice.

**Checked facts.** Some conclusions are easy for code and easy for a model to get wrong: who finished ahead, how many stops each driver made, who degraded more. Code computes these from the laps and appends them to the latest lap-loading result, marked `CHECKED FACTS`. The system prompt says never to contradict them, and to say so first when the question assumes something they rule out. `race_summary` does the same job at the level of the whole race. It is what let the larger model answer an undercut question with "Verstappen led every lap, so there was no car ahead to undercut", as the previous post described.

**A cacheable prefix.** The system prompt is long and identical for every question. The per-question guidance, like the method for a tyre question or the data warnings, is appended after it, so the long part stays an identical prefix that providers can cache.

**Ceilings everywhere.** Script output is capped at 6,000 characters and error output at the last 1,500. Every stored event field is capped at 8,000 characters. One bad `print(df)` would otherwise fill the context, and the stream to the browser with it.

## Checking every number

The previous post told the story of an agent that said Hamilton's tyres were getting faster. A model that reads numbers off its own output and copies them into prose will sometimes copy the wrong one, round one oddly, or invent one. So every answer goes through a check that uses no model:

1. Pull out every claim: a number with a decimal point or a unit, or a lap time like `1:37.221`. Bare integers like lap numbers and years are skipped, since they would mostly be noise.
2. Collect every number from successful tool output, and from the question itself.
3. A claim passes if some evidence value matches at the precision the answer used, allowing for milliseconds written as seconds.

```python
def _matches(claim: Claim, values: list[float]) -> bool:
    # same value, or a ms/s conversion, at the precision the answer wrote it
    factors = (1.0, 0.001, 1000.0) + ((100.0,) if claim.unit == "%" else ())
    tolerance = 0.5 * 10**-claim.decimals + 1e-9
    return any(abs(v * f - claim.value) <= tolerance for v in values for f in factors)
```

*From `checker.py`.*

Two things do not count as evidence: the first row a loader prints to show the file format, and a script's run time. A second check flags values that are physically impossible, whatever printed them: over 7 g, over 380 km/h, more than 1 s per lap of degradation, a pit-stop swing over 60 s. If either check finds something, the model gets one chance to revise. If the answer still fails, it is shown with the doubtful numbers marked, and the run records a warning.

This is the book's *reflection* idea, done by code. It is cheaper and more predictable than asking a second model to review the answer, and it has a clear limit. It proves a number came from the computation. It cannot prove the computation was the right one. In our tests the analyst said Antonelli led Canada on lap 20, when Russell did. That number was in the tool output, so the check passed it. A reviewer that judges the method is still on our list.

## From events to a graph

Everything the loop does is recorded as an event: `run_start`, `plan`, `llm_call`, `thought`, `tool_start`, `tool_end`, `chart`, `warning`, `final`. Each has a sequence number and a time. The Flask route streams them to the browser as server-sent events as they happen, and stores them with the run.

One stream, three uses: the live view, the saved run you can open later, and the replay on the demo page, which feeds stored events through the same code at 1.4 times speed. In the browser, a pure reducer folds the events into a run state, so the screen is always a function of the events received so far:

```ts
export function reduceEvents(events: AnalystEvent[]): AnalystRunState {
  return events.reduce(applyEvent, emptyRun)
}
```

### The DAG

The graph has one node per tool call. Calls the model issued in the same turn are siblings, and each one depends on every call of the turn before. The first turn depends on the question:

```ts
export function edgesOf(run: AnalystRunState): AnalystEdge[] {
  const rounds = [...new Set(run.steps.map((s) => s.round))].sort((a, b) => a - b)
  const edges: AnalystEdge[] = []
  rounds.forEach((round, i) => {
    const sources = i === 0 ? [QUESTION_ID] : run.steps.filter((s) => s.round === rounds[i - 1]).map((s) => s.id)
    for (const target of run.steps.filter((s) => s.round === round)) {
      for (const source of sources) {
        edges.push({
          id: `${source}->${target.id}`,
          source,
          target: target.id,
          state: target.state === 'running' ? 'running' : target.state === 'error' ? 'error' : 'done',
        })
      }
    }
  })
  return edges
}
```

*From `lib/analyst-graph.ts`; running edges are drawn dashed.*

![The run graph for the demo: question, find_sessions, four parallel loaders, one Python script, answer](/blog/analyst/dag.svg)

*In the replay the session search and the four loads are drawn as model turns. In a live run code makes those calls, and the trace labels that round "Loaded by code" instead of numbering it as a turn.*

We chose edges from turn order on purpose. Real data edges would say which file each script read, and the loop does not know that without parsing the model's code. What it does know for certain is that the model saw every result of turn two before it wrote the script in turn three. An honest coarse graph was better than a detailed guessed one.

Layout is a custom function, not a general graph library. Each turn gets a column, left to right. A turn with three or more parallel steps takes two grid columns and lays them out two across, so parallel work reads as a block rather than a tall tower. The grid wraps when the canvas runs out of width, measured as it resizes. The canvas itself is React Flow.

![The demo mid-run: two loaders still working, the trace reads "Analysing · 5 steps"](/blog/analyst/analyst-running.webp)

*Mid-run. Running steps pulse on the canvas, their edges are dashed, and the bar at the bottom says what is in progress.*

## What the model was thinking

"Show the reasoning" can mean two things. We do not show hidden chain-of-thought, and much of it would not help a reader anyway. What we show is what the model chose to say and do: the one-line reason we ask it to give with each tool call, the call itself, and the output it saw. This is the reason-then-act pattern from the ReAct paper, made visible.

![The reasoning trace, opened: three turns, each with the model's reason and its steps, and the Python step expanded to show its output](/blog/analyst/analyst-trace.webp)

The trace folds under one line that reads "Analysing · 4 steps" while the agent works and "Analysed in 6 steps" when it is done. It opens by itself while the run is live and folds once the answer arrives, unless the reader has opened or closed it by hand. Each step's title is in the tense of its state: "Loading laps" while it runs, "Loaded laps" when done, "Failed to load laps" on an error. Icons are decoration, so the title is the only place a screen reader learns the state.

A failed script shows a Python traceback, which is mostly frames from inside pandas. The trace parses it and shows the exception first, then the lines of the model's own script, with the library frames folded away:

```ts
/** Our scripts run as /code/run_<id>.py; anything else is a library frame. */
function isOwn(file: string): boolean {
  return /\/code\/run_[0-9a-f]+\.py$/.test(file) || file === '<string>'
}
```

So a reader sees `KeyError: 'lap_time_ms'` at "script line 5" rather than twenty lines of `frame.py`. "Inspect step" opens the full record of a step: the model's thinking for that turn, the exact call, the full code and the raw output.

![The step inspector on the Python step: the full script and its output](/blog/analyst/analyst-inspector.webp)

## The decisions, in one place

| Decision | What we chose | What we gave up |
|---|---|---|
| Who decides the path | Code, with the agent inside one stage | Questions that need a path we did not foresee get the full loop, the slowest one |
| Reading the question | One small JSON call that never raises | A wrong label costs a longer path, not an error |
| Missing data | Code refuses before any agent turn | Refusals are only as good as the session lookup |
| Simple questions | One call over a code-built digest, with an exit | Two calls when the exit is taken |
| First loads | Code preloads them as fake tool calls | Loads for drivers the model may not need |
| Analysis | The model writes Python against a tested library | Code is harder to check than a fixed tool's arguments |
| Sandbox state | Fresh process, replay successful scripts | Each script repeats earlier work |
| Parallelism | Loaders together, scripts one at a time | Scripts in the same turn wait for each other |
| Number check | Deterministic, then one revision | Cannot catch a right-looking number from the wrong method |
| Graph edges | Turn order, all to all | No data-level edges |

## What it costs, and what is still open

On `gpt-4o-mini`, ten simple questions cost $0.019 in total, with a median of 15.5 s each. The cap per question is $0.03. The larger model we tested was more accurate on hard questions, at about five times the cost and around two minutes a question. Those numbers come from the [previous post's](/blog/rebuilding-the-pitwall-agent-as-an-analyst) hand-checked runs; we have not rerun them since adding the one-call path and preloading.

The open gaps:

- **No reviewer of method.** The number check proves where a number came from, not whether the method was right. A model-based verifier, in the style of DS-STAR, is the obvious next step and the most expensive one.
- **Coarse graph.** Edges show turn order, not data flow.
- **Replay grows with the run.** Fine at a handful of scripts, and the reason scripts are capped by the turn budget.
- **A weaker sandbox on Fly** than a container, accepted because the sandbox holds no secrets.
- **Routing.** Every question uses the same model. Simple questions should go to a cheap model and hard ones to a larger one.
- **The demo is a replay.** Its numbers are real; its narration is scripted, as the banner says.

If you want to see it run, the [demo](/analyst/demo) replays the Hamilton and Russell question with every step open to inspect.

## References

1. Hur, J. and Song, Y. *Build an AI Agent (From Scratch).* Manning Publications, MEAP version 3, 2026. [manning.com](https://www.manning.com). Source of the agent definition (LLM, tools, loop), the ladder of agency, the case for combining workflows and agents, and the five context engineering strategies used above.
2. Yao, S. et al. *ReAct: Synergizing Reasoning and Acting in Language Models.* arXiv:2210.03629, 2022. [arxiv.org/abs/2210.03629](https://arxiv.org/abs/2210.03629). The reason-then-act pattern the trace shows.
3. Liu, N. F. et al. *Lost in the Middle: How Language Models Use Long Contexts.* arXiv:2307.03172, 2023. [arxiv.org/abs/2307.03172](https://arxiv.org/abs/2307.03172). Why we keep rows out of the context and clip outputs.
4. Hong, K., Troynikov, A. and Huber, J. *Context Rot: How Increasing Input Tokens Impacts LLM Performance.* Chroma, 2025. [research.trychroma.com/context-rot](https://research.trychroma.com/context-rot).
5. Nam, J. et al. *DS-STAR: Data Science Agent via Iterative Planning and Verification.* arXiv:2509.21825, 2025. [arxiv.org/abs/2509.21825](https://arxiv.org/abs/2509.21825). A verifier that judges whether a plan is sufficient, which we have not yet built.
