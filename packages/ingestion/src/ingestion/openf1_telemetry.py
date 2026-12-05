"""
Lap telemetry from OpenF1, for sessions FastF1 can no longer load.

OpenF1 serves car data (speed, rpm, gear, throttle, brake, DRS) and car
positions as two separate time series, each a few samples per second. This
module cuts them into laps, adds the position to every car sample, integrates
speed into distance, and writes the same lap artifacts FastF1 ingestion does.

Differences from FastF1 telemetry:
* distance_m is integrated from speed, so it drifts by a little over a lap.
* Qualifying keeps each driver's three fastest laps (OpenF1 does not say which
  segment a lap belongs to).
* A lap with no start time in OpenF1 (often lap 1) is skipped.

Usage (from the repo root):
    uv run --env-file .env python -m ingestion.openf1_telemetry --year 2026 --list
    uv run --env-file .env python -m ingestion.openf1_telemetry --year 2026 \
        --gp "Las Vegas" --session Q --dry-run
    uv run --env-file .env python -m ingestion.openf1_telemetry --year 2026 --missing
"""

from __future__ import annotations

import argparse
from bisect import bisect_left
from datetime import datetime, timedelta

import structlog
from sqlalchemy import text

from ingestion import openf1_client as of1
from ingestion.config import settings
from ingestion.loader import _get_engine, load_telemetry

log = structlog.get_logger()

TELEMETRY_SESSIONS = ("R", "Q", "SQ")
QUALI_LAPS_PER_DRIVER = 3
# Fewer samples than this cannot describe a lap (a normal lap has several hundred).
MIN_SAMPLES_PER_LAP = 100


def _when(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _timed(rows: list[dict]) -> tuple[list[datetime], list[dict]]:
    """Rows in time order, with their parsed times alongside."""
    pairs = sorted(
        ((_when(r["date"]), r) for r in rows if r.get("date")), key=lambda p: p[0]
    )
    return [p[0] for p in pairs], [p[1] for p in pairs]


def _position_at(
    times: list[datetime], rows: list[dict], when: datetime
) -> tuple[float | None, float | None]:
    """x and y at a moment, interpolated between the two nearest position rows."""
    if not times:
        return None, None
    after = bisect_left(times, when)
    if after <= 0:
        return rows[0].get("x"), rows[0].get("y")
    if after >= len(times):
        return rows[-1].get("x"), rows[-1].get("y")
    left, right = rows[after - 1], rows[after]
    span = (times[after] - times[after - 1]).total_seconds()
    share = (when - times[after - 1]).total_seconds() / span if span else 0.0

    def mix(key: str) -> float | None:
        a, b = left.get(key), right.get(key)
        return None if a is None or b is None else a + (b - a) * share

    return mix("x"), mix("y")


def lap_samples(
    car: tuple[list[datetime], list[dict]],
    location: tuple[list[datetime], list[dict]],
    start: datetime,
    duration_s: float,
) -> list[dict]:
    """The car samples of one lap, with distance from the line and position."""
    car_times, car_rows = car
    end = start + timedelta(seconds=duration_s)
    first = bisect_left(car_times, start)
    last = bisect_left(car_times, end)

    samples: list[dict] = []
    distance = 0.0
    previous_time, previous_speed = start, None
    for when, row in zip(car_times[first:last], car_rows[first:last]):
        speed = row.get("speed")
        if speed is None:
            continue
        mean_speed = speed if previous_speed is None else (speed + previous_speed) / 2
        distance += mean_speed / 3.6 * (when - previous_time).total_seconds()
        previous_time, previous_speed = when, speed
        x, y = _position_at(*location, when)
        samples.append(
            {
                "speed_kmh": speed,
                "rpm": row.get("rpm"),
                "gear": row.get("n_gear"),
                "throttle_pct": row.get("throttle"),
                "brake": bool(row.get("brake")),
                "drs": row.get("drs"),
                "distance_m": distance,
                "x_pos": x,
                "y_pos": y,
                "sample_order": len(samples),
            }
        )
    return samples


def pick_laps(laps: list[dict], wanted: set[int], session_type: str) -> list[dict]:
    """The OpenF1 laps of one driver worth storing.

    wanted: lap numbers we hold a valid (timed, not deleted) lap for.
    """
    usable = [
        lap
        for lap in laps
        if lap.get("lap_number") in wanted
        and lap.get("date_start")
        and lap.get("lap_duration")
    ]
    if session_type == "R":
        return usable
    return sorted(usable, key=lambda lap: lap["lap_duration"])[:QUALI_LAPS_PER_DRIVER]


def _valid_laps(session_key: int) -> dict[int, set[int]]:
    """driver_number -> lap numbers that have a time and were not deleted."""
    with _get_engine().connect() as conn:
        rows = conn.execute(
            text(
                "SELECT driver_number, lap_number FROM lap_times "
                "WHERE session_key = :sk AND lap_time_ms IS NOT NULL "
                "AND deleted = FALSE"
            ),
            {"sk": session_key},
        ).all()
    found: dict[int, set[int]] = {}
    for driver, lap in rows:
        found.setdefault(driver, set()).add(lap)
    return found


def extract_session(
    session_key: int, session_type: str, only_drivers: int | None = None
) -> list[dict]:
    """Telemetry rows for a stored session. Raises OpenF1Error on a failed request,
    so a half-downloaded session is never written."""
    laps = of1._get_json("laps", {"session_key": session_key}, strict=True)
    valid = _valid_laps(session_key)
    drivers = sorted(valid)[:only_drivers]

    rows: list[dict] = []
    for driver in drivers:
        mine = [lap for lap in laps if lap.get("driver_number") == driver]
        chosen = pick_laps(mine, valid[driver], session_type)
        if not chosen:
            continue
        query = {"session_key": session_key, "driver_number": driver}
        car = _timed(of1._get_json("car_data", query, strict=True))
        location = _timed(of1._get_json("location", query, strict=True))
        kept = 0
        for lap in chosen:
            samples = lap_samples(
                car, location, _when(lap["date_start"]), lap["lap_duration"]
            )
            if len(samples) < MIN_SAMPLES_PER_LAP:
                continue
            kept += 1
            for sample in samples:
                rows.append(
                    {
                        "session_key": session_key,
                        "driver_number": driver,
                        "lap_number": lap["lap_number"],
                        **sample,
                    }
                )
        log.info(
            "openf1_telemetry.driver_done",
            driver=driver,
            laps=kept,
            skipped=len(chosen) - kept,
        )
    return rows


def sessions(year: int) -> list[dict]:
    """Stored sessions that should have telemetry, with what they have now."""
    with _get_engine().connect() as conn:
        found = conn.execute(
            text(
                """
                SELECT s.session_key, s.gp_name, s.session_type,
                  (SELECT count(*) FROM lap_times l
                    WHERE l.session_key = s.session_key) AS laps,
                  (SELECT count(*) FROM telemetry_artifacts t
                    WHERE t.session_key = s.session_key) AS telemetry_laps
                FROM sessions s
                WHERE s.year = :year AND s.session_type = ANY(:types)
                ORDER BY s.date_start
                """
            ),
            {"year": year, "types": list(TELEMETRY_SESSIONS)},
        ).mappings()
        return [dict(row) for row in found]


def missing_sessions(year: int) -> list[dict]:
    """Stored sessions of the year that have laps but no telemetry yet."""
    return [s for s in sessions(year) if s["laps"] and not s["telemetry_laps"]]


def _lap_count(rows: list[dict]) -> int:
    return len({(r["driver_number"], r["lap_number"]) for r in rows})


def store_session(session_key: int, session_type: str) -> int:
    """Fetch one stored session's lap telemetry and write it. Returns laps stored.

    Raises OpenF1Error on a failed request, before anything is written.
    """
    rows = extract_session(session_key, session_type)
    if rows:
        load_telemetry(rows, session_key)
    return _lap_count(rows)


def _import(session: dict, dry_run: bool) -> int:
    key, kind = session["session_key"], session["session_type"]
    label = f"{session['gp_name']} {kind}"
    if not dry_run:
        laps = store_session(key, kind)
        print(
            f"{label}: stored {laps} laps"
            if laps
            else f"{label}: no telemetry returned, nothing written"
        )
        return laps
    rows = extract_session(key, kind, only_drivers=1)
    laps = _lap_count(rows)
    top = max((r["speed_kmh"] for r in rows), default=0)
    longest = max((r["distance_m"] for r in rows), default=0)
    print(
        f"DRY RUN {label}: first driver only, {laps} laps, {len(rows)} samples, "
        f"top speed {top:.0f} km/h, longest lap {longest:.0f} m. Nothing written."
    )
    return laps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lap telemetry from OpenF1")
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--list", action="store_true", help="show telemetry coverage")
    parser.add_argument(
        "--missing", action="store_true", help="every session with no telemetry"
    )
    parser.add_argument("--gp", help='part of the GP name, e.g. "Las Vegas"')
    parser.add_argument("--session", choices=TELEMETRY_SESSIONS)
    parser.add_argument(
        "--dry-run", action="store_true", help="fetch one driver, write nothing"
    )
    parser.add_argument(
        "--force", action="store_true", help="replace telemetry already stored"
    )
    args = parser.parse_args(argv)

    stored = sessions(args.year)
    if args.list:
        for s in stored:
            print(
                f"{s['gp_name']:28} {s['session_type']:3} laps={s['laps']:5} "
                f"telemetry_laps={s['telemetry_laps']}"
            )
        return 0

    if args.missing:
        chosen = [s for s in stored if s["laps"] and not s["telemetry_laps"]]
    elif args.gp and args.session:
        chosen = [
            s
            for s in stored
            if args.gp.casefold() in s["gp_name"].casefold()
            and s["session_type"] == args.session
        ]
        if not chosen:
            print("no stored session matches; check --list")
            return 1
    else:
        parser.error("give --list, --missing, or both --gp and --session")

    if not args.dry_run and settings.telemetry_storage_mode.strip().lower() != "files":
        print(
            "TELEMETRY_STORAGE_MODE is not 'files': refusing to write samples into "
            "Postgres. Run with --env-file .env."
        )
        return 2

    failed = []
    for session in chosen:
        label = f"{session['gp_name']} {session['session_type']}"
        if session["telemetry_laps"] and not (args.force or args.dry_run):
            print(
                f"{label}: already has {session['telemetry_laps']} laps, "
                "skipped (use --force to replace)"
            )
            continue
        try:
            _import(session, args.dry_run)
        except of1.OpenF1Restricted as exc:
            print(f"OpenF1 is blocking access (a live session is running): {exc}")
            return 2
        except of1.OpenF1Error as exc:
            failed.append(label)
            print(f"{label}: request failed, nothing written: {exc}")
    if failed:
        print(f"{len(failed)} session(s) failed: run the same command again")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
