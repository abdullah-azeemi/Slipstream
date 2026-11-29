"""Guards added after the analytical eval: DataFrame rows and impossible values."""

import pandas as pd

from backend.analyst import checker
from backend.analyst.client import Reply
from backend.analyst.loop import run_analyst
from backend.f1lab.pit import pit_losses
from backend.f1lab.report import degradation_by_stint


def _laps():
    rows = []
    for n in range(2, 21):
        rows.append(
            {
                "lap_number": n,
                "stint": 1,
                "compound": "HARD",
                "lap_time_ms": 95000 + n,
                "pit_in_time_ms": None,
                "pit_out_time_ms": None,
            }
        )
    return rows


def test_f1lab_accepts_a_dataframe():
    laps = _laps()
    frame = pd.DataFrame(laps)
    assert pit_losses(frame, 20) == pit_losses(laps, 20)
    assert degradation_by_stint(frame, 20) == degradation_by_stint(laps, 20)


def test_impossible_values_are_found():
    answer = (
        "Albon: 1414.25 g\n"
        "Potential gain from pitting: 111.01 seconds.\n"
        "Top speed 412 km/h\n"
        "Degradation was 2.5 s/lap."
    )
    assert checker.find_implausible(answer) == [
        "1414.25 g",
        "111.01 seconds",
        "412 km/h",
        "2.5 s/lap",
    ]


def test_ordinary_values_pass():
    answer = (
        "Peak 4.8 g at 320 km/h.\n"
        "Pit loss 20.1 s.\n"
        "Total race time 5451.8 s.\n"
        "He was 1.4 s per lap faster. Degradation 0.08 s/lap."
    )
    assert checker.find_implausible(answer) == []


class _Stubborn:
    """A model that repeats the same impossible answer after the review."""

    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools):
        self.calls += 1
        return Reply("Peak was 1414 g.", [], 0.0, 1, 1)


def test_loop_asks_for_a_revision_then_flags_the_answer():
    llm = _Stubborn()
    result = run_analyst("peak g?", llm=llm, toolbox=None, check_numbers=True)
    assert llm.calls == 2
    assert "**Implausible:**" in result.answer
    assert any(e.get("code") == "implausible_values" for e in result.events)
