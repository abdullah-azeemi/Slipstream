"""Data warnings that code raises itself, so they do not depend on the model.

Each warning is {severity, code, message}. The workflow records them as events
and tells the agent about them.
"""

from __future__ import annotations

from backend.analyst.prepare import Plan
from backend.analyst.tools import ToolBox
from backend.f1lab import data, report, sanity
from backend.f1lab.pace import is_missing
from backend.f1lab.pit import pit_losses

# Below this a degradation fit explains too little of the lap-time spread.
MIN_R2 = 0.3
# Categories whose answer rests on degradation or pit-loss numbers.
CHECKED = ("tyres", "strategy", "what_if")


def _warning(severity: str, code: str, message: str) -> dict:
    return {"severity": severity, "code": code, "message": message}


def driver_warnings(name: str, laps: list[dict], total_laps: int) -> list[dict]:
    """Doubts about one driver's race: missing times, noisy stints, odd stops."""
    found: list[dict] = []
    missing = sum(is_missing(lap.get("lap_time_ms")) for lap in laps)
    if missing:
        found.append(
            _warning(
                "warning",
                "lap_times_missing",
                f"{name}: {missing} of {len(laps)} laps have no time, so gaps may be unknown",
            )
        )
    for stint in report.degradation_by_stint(laps, total_laps):
        where = f"{name} stint {stint.stint} ({stint.compound})"
        slope = stint.corrected_slope_s_per_lap
        for issue in sanity.check_degradation(slope, fuel_corrected=True):
            found.append(
                _warning(issue.severity, issue.code, f"{where}: {issue.message}")
            )
        if stint.r2 < MIN_R2:
            found.append(
                _warning(
                    "warning",
                    "deg_noisy",
                    f"{where}: r2 {stint.r2:.2f} is too low to read a degradation rate",
                )
            )
    for stop in pit_losses(laps, total_laps):
        for issue in sanity.check_pit_loss(stop.loss_s, stop.condition):
            message = f"{name} lap {stop.lap_in}: {issue.message}"
            found.append(_warning(issue.severity, issue.code, message))
    return found


def race_warnings(plan: Plan, session: dict, toolbox: ToolBox) -> list[dict]:
    """Warnings for the drivers a race question names."""
    if plan.category not in CHECKED or session["session_type"] != "R":
        return []
    key = session["session_key"]
    with toolbox.conn_factory() as conn:
        laps = data.load_laps(conn, key, include_deleted=True)
        numbers = [data.resolve_driver_number(conn, key, d) for d in plan.drivers]
    total = data.race_length(laps)
    found: list[dict] = []
    for name, number in zip(plan.drivers, numbers):
        own = [lap for lap in laps if lap["driver_number"] == number]
        if own:
            found += driver_warnings(name, own, total)
    return found
