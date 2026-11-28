"""Facts for a simple race question, selected and computed by code.

A small model misreads a 22-driver table, so it never gets one. Code picks the
drivers the question names, computes fastest laps and weather, and writes short
sentences. The model only words the answer.
"""

from __future__ import annotations

import re

from sqlalchemy import text

from backend.analyst.prepare import Plan
from backend.analyst.tools import ToolBox
from backend.f1lab import data, report

_STATUS = {"4": "Safety car", "6": "Virtual safety car", "5": "Red flag"}
_ASKED_LAP = re.compile(r"\blap (\d+)\b", re.I)


def asked_lap(question: str) -> int | None:
    """The lap number the question names, if any."""
    match = _ASKED_LAP.search(question)
    return int(match[1]) if match else None


def _fastest(laps: list[dict]) -> dict | None:
    timed = [lap for lap in laps if lap.get("lap_time_ms") and not lap.get("deleted")]
    return min(timed, key=lambda lap: lap["lap_time_ms"], default=None)


def _lap_time(lap: dict) -> str:
    return f"{lap['lap_time_ms'] / 1000:.3f} s on lap {lap['lap_number']}"


def _driver_lines(row: dict, name: str, own: list[dict]) -> list[str]:
    stops = [
        f"lap {s['lap_in']} ({s['condition']}"
        + (f", {s['loss_s']} s lost" if s["loss_s"] is not None else "")
        + ")"
        for s in row["stops"]
    ]
    lines = [
        f"{name}: finished P{row['final_position']} and completed {row['laps']} laps.",
        f"{name} tyres in order: {' then '.join(row['compounds'])}.",
        f"{name} pit stops: {len(stops)}"
        + (f", on {'; '.join(stops)}." if stops else "."),
    ]
    best = _fastest(own)
    if best:
        lines.append(f"{name} fastest lap: {_lap_time(best)}.")
    return lines


def _elapsed(own: list[dict], number: int) -> float | None:
    """Race time at the end of a lap, or None when any lap up to it has no time."""
    times = {lap["lap_number"]: lap.get("lap_time_ms") for lap in own}
    # the number comes from the question: never build a list longer than the race
    if number > max(times, default=0):
        return None
    wanted = [times.get(n) for n in range(1, number + 1)]
    return None if not wanted or None in wanted else sum(wanted) / 1000


def _gap_line(
    first: int, second: int, number: int, own: dict, names: dict
) -> str | None:
    a, b = _elapsed(own[first], number), _elapsed(own[second], number)
    if a is None or b is None:
        return None
    behind, ahead = (first, second) if a > b else (second, first)
    return (
        f"At the end of lap {number}, {names[behind]} was {abs(a - b):.3f} s "
        f"behind {names[ahead]}."
    )


def _track_status_line(leader_laps: list[dict]) -> str:
    found = []
    for code, label in _STATUS.items():
        on = [
            lap["lap_number"]
            for lap in leader_laps
            if code in str(lap.get("track_status") or "")
        ]
        if on:
            found.append(f"{label} on laps {', '.join(map(str, on))}")
    return "Interruptions: " + ("; ".join(found) if found else "none recorded") + "."


def _lap_lines(number: int, laps: list[dict], asked: list, names: dict) -> list[str]:
    """The leader on one lap, and what each asked driver did on it."""
    at = [lap for lap in laps if lap["lap_number"] == number]
    lines = [
        f"Leader on lap {number}: {names[lap['driver_number']]}."
        for lap in at
        if lap.get("position") == 1
    ]
    # a lap with no position still has a time and a tyre worth reporting
    mine = sorted(
        (lap for lap in at if lap["driver_number"] in asked),
        key=lambda lap: lap.get("position") or 99,
    )
    for lap in mine:
        facts = []
        if lap.get("position"):
            facts.append(f"was P{lap['position']}")
        if lap.get("lap_time_ms"):
            facts.append(f"lap time {lap['lap_time_ms'] / 1000:.3f} s")
        if lap.get("compound"):
            facts.append(f"on {lap['compound']} tyres")
        if facts:
            who = names[lap["driver_number"]]
            lines.append(f"Lap {number}: {who} {', '.join(facts)}.")
    timed = sorted(
        (lap for lap in mine if lap.get("lap_time_ms")),
        key=lambda lap: lap["lap_time_ms"],
    )
    if len(timed) == 2:
        fast, slow = timed
        lines.append(
            f"On lap {number} alone, {names[fast['driver_number']]} was "
            f"{(slow['lap_time_ms'] - fast['lap_time_ms']) / 1000:.3f} s quicker than "
            f"{names[slow['driver_number']]}."
        )
    return lines


def race_digest(question: str, plan: Plan, session: dict, toolbox: ToolBox) -> str:
    key = session["session_key"]
    with toolbox.conn_factory() as conn:
        laps = data.load_laps(conn, key, include_deleted=True)
        roster = conn.execute(
            text(
                "SELECT driver_number, abbreviation, full_name FROM drivers "
                "WHERE session_key = :sk"
            ),
            {"sk": key},
        ).all()
        asked = [data.resolve_driver_number(conn, key, d) for d in plan.drivers]
        weather = conn.execute(
            text(
                "SELECT avg(air_temp_c), avg(track_temp_c), bool_or(rainfall) "
                "FROM weather_events WHERE session_key = :sk"
            ),
            {"sk": key},
        ).one()

    codes = {row[0]: row[1] for row in roster}
    names = {row[0]: f"{row[2]} ({row[1]})" for row in roster}
    summary = report.race_summary(laps, codes)
    rows = {row["driver"]: row for row in summary["drivers"]}
    number_of = {code: number for number, code in codes.items()}
    own: dict[int, list[dict]] = {}
    for lap in laps:
        own.setdefault(lap["driver_number"], []).append(lap)
    order = [number_of[row["driver"]] for row in summary["drivers"]]

    lines = [
        f"{session['year']} {session['gp_name']}, race of {summary['race_laps']} laps. "
        "Positions come from lap data, not official results.",
        f"Winner: {names[order[0]]}.",
        "Top three: "
        + ", ".join(f"P{i} {names[n]}" for i, n in enumerate(order[:3], 1))
        + ".",
    ]
    best = _fastest(laps)
    if best:
        lines.append(
            f"Fastest lap of the race: {names[best['driver_number']]}, "
            f"{_lap_time(best)}."
        )
    named = list(dict.fromkeys(n for n in asked if n in own))
    for number in named:
        lines += _driver_lines(rows[codes[number]], names[number], own[number])
    lap_asked = asked_lap(question)
    if len(named) == 2:
        both = min(max(lap["lap_number"] for lap in own[n]) for n in named)
        at_lap = both if lap_asked is None else lap_asked
        if gap := _gap_line(*named, at_lap, own, names):
            lines.append(gap)
    lines.append(_track_status_line(own[order[0]]))
    air, track, rain = weather
    if air is not None:
        lines.append(
            f"Weather: average air temperature {float(air):.2f} °C, average track "
            f"temperature {float(track):.2f} °C. "
            + ("Rain was recorded." if rain else "No rain was recorded.")
        )
    if lap_asked is not None:
        lines += _lap_lines(lap_asked, laps, asked, names)
    return "\n".join(lines)
