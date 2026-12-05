"""
Recompute ``lap_times.quali_segment`` for stored qualifying sessions from OpenF1.

Sessions ingested with FastF1 before the split moved to the session status
timeline got Q1/Q2/Q3 from a "more than 5 minutes between lap starts" guess.
Short breaks and red flags break that guess (Singapore 2026 came out as
21 / 10 / 0 drivers). OpenF1 race control tags every message with its
``qualifying_phase``, so it gives the exact split for 2023+ sessions. Only
``quali_segment`` is touched; every other column stays as ingested.

    uv run python -m ingestion.repair_quali_segments --year 2026            # dry run
    uv run python -m ingestion.repair_quali_segments --year 2026 --apply
    uv run python -m ingestion.repair_quali_segments --session-key 11384 --apply
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict

import structlog
from sqlalchemy import text

from ingestion import openf1_client as of1
from ingestion.loader import _get_engine
from ingestion.openf1_ingest import quali_segment_map

log = structlog.get_logger()

Key = tuple[int, int]  # (driver_number, lap_number)


def drivers_per_segment(
    segments: dict[Key, int | None], timed: set[Key]
) -> dict[int, int]:
    """How many drivers set a timed lap in each part: 22 / 16 / 10 on a 22-car grid."""
    drivers: dict[int, set[int]] = defaultdict(set)
    for key in timed:
        segment = segments.get(key) or 1  # the API files unknown laps under Q1
        drivers[segment].add(key[0])
    return {seg: len(drivers[seg]) for seg in (1, 2, 3)}


def changes(stored: dict[Key, int | None], fresh: dict[Key, int]) -> dict[Key, int]:
    """Laps whose stored segment differs from OpenF1's; laps OpenF1 cannot place stay as they are."""
    return {
        key: seg for key, seg in fresh.items() if key in stored and stored[key] != seg
    }


def _stored(session_key: int) -> tuple[dict[Key, int | None], set[Key]]:
    with _get_engine().connect() as conn:
        rows = conn.execute(
            text("""
                SELECT driver_number, lap_number, quali_segment,
                       lap_time_ms IS NOT NULL AND NOT deleted AS timed
                FROM lap_times WHERE session_key = :sk
            """),
            {"sk": session_key},
        ).all()
    stored = {(int(r.driver_number), int(r.lap_number)): r.quali_segment for r in rows}
    timed = {(int(r.driver_number), int(r.lap_number)) for r in rows if r.timed}
    return stored, timed


def _write(session_key: int, updates: dict[Key, int]) -> None:
    with _get_engine().begin() as conn:
        conn.execute(
            text("""
                UPDATE lap_times SET quali_segment = :seg
                WHERE session_key = :sk AND driver_number = :dn AND lap_number = :ln
            """),
            [
                {"sk": session_key, "dn": dn, "ln": ln, "seg": seg}
                for (dn, ln), seg in updates.items()
            ],
        )


def repair_session(session_key: int, *, apply: bool) -> dict:
    stored, timed = _stored(session_key)
    fresh = quali_segment_map(
        of1.fetch_laps(session_key, strict=True),
        of1.fetch_race_control(session_key, strict=True),
    )
    if not fresh:
        return {"session_key": session_key, "status": "no OpenF1 phases"}
    updates = changes(stored, fresh)
    after = {**stored, **updates}
    if apply and updates:
        _write(session_key, updates)
    return {
        "session_key": session_key,
        "drivers_before": drivers_per_segment(stored, timed),
        "drivers_after": drivers_per_segment(after, timed),
        "laps_changed": len(updates),
        "moves": dict(Counter(f"{stored[k]}->{seg}" for k, seg in updates.items())),
        "timed_laps_moved": sum(1 for k in updates if k in timed),
        "examples": [
            f"car {dn} lap {ln}: {stored[(dn, ln)]}->{seg}"
            for (dn, ln), seg in sorted(updates.items())[:3]
        ],
        "written": apply and bool(updates),
    }


def _quali_sessions(year: int) -> list[tuple[int, str, str]]:
    with _get_engine().connect() as conn:
        return [
            (int(r.session_key), r.gp_name, r.session_type)
            for r in conn.execute(
                text("""
                    SELECT session_key, gp_name, session_type FROM sessions
                    WHERE year = :y AND session_type IN ('Q', 'SQ')
                    ORDER BY date_start
                """),
                {"y": year},
            )
        ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recompute quali segments from OpenF1")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument(
        "--year", type=int, help="every Q/SQ session of the year (2023+)"
    )
    target.add_argument("--session-key", type=int)
    parser.add_argument(
        "--apply", action="store_true", help="write the changes (default: dry run)"
    )
    args = parser.parse_args(argv)

    sessions = (
        [(args.session_key, "", "")] if args.session_key else _quali_sessions(args.year)
    )
    for key, gp, code in sessions:
        try:
            report = repair_session(key, apply=args.apply)
        except of1.OpenF1Error as exc:
            report = {"session_key": key, "status": f"OpenF1 error: {exc}"}
        print(gp, code, report)
    if not args.apply:
        print("Dry run: nothing written. Add --apply to save.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
