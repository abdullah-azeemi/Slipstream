"""Conclusions that code draws itself, so the model cannot reverse them."""

from backend.analyst.client import Reply, ToolCall
from backend.analyst.loop import run_analyst
from backend.analyst.tools import ToolOutput
from backend.f1lab.report import race_verdicts


def _laps(position, slope_ms, noise_ms=0):
    return [
        {
            "lap_number": n,
            "stint": 1,
            "compound": "MEDIUM",
            "position": position,
            # cancels the fuel correction, leaving slope_ms of degradation
            "lap_time_ms": 95000 + n * (slope_ms - 50) + noise_ms * (n % 2),
        }
        for n in range(1, 31)
    ]


def test_names_who_degraded_more_and_who_finished_ahead():
    text = "\n".join(race_verdicts({"HAM": _laps(2, 20), "LEC": _laps(3, 70)}, 30))
    assert "LEC degraded MORE than HAM." in text
    assert "HAM finished AHEAD of LEC." in text


def test_a_noisy_fit_gives_no_degradation_conclusion():
    drivers = {"HAM": _laps(2, 1, noise_ms=900), "LEC": _laps(3, 70)}
    text = "\n".join(race_verdicts(drivers, 30))
    assert "do NOT conclude" in text and "degraded MORE" not in text


def test_a_driver_who_led_every_lap_has_no_car_ahead():
    [line] = race_verdicts({"VER": _laps(1, 20)}, 30)
    assert "no car ahead" in line and "Pit stops: 0." in line


class _Box:
    def call(self, name, args):
        return ToolOutput("laps staged")

    def verdicts(self):
        return "CHECKED FACTS: HAM finished AHEAD of LEC."


class _Model:
    def __init__(self):
        self.seen = []

    def chat(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        if len(self.seen) == 1:
            return Reply("", [ToolCall("1", "load_laps", "{}")], 0.0, 1, 1)
        return Reply("Done.", [], 0.0, 1, 1)


def test_the_model_sees_the_verdicts_with_the_tool_result():
    model = _Model()
    run_analyst("q", llm=model, toolbox=_Box())
    last = model.seen[1][-1]
    assert last["role"] == "tool" and "CHECKED FACTS" in last["content"]
