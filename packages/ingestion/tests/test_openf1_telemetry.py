"""Lap cutting, distance and position for OpenF1 telemetry (no network, no DB)."""

from datetime import datetime, timedelta, timezone

import pytest

from ingestion.openf1_telemetry import _timed, lap_samples, pick_laps

START = datetime(2026, 11, 22, 6, 0, tzinfo=timezone.utc)


def _at(seconds: float) -> str:
    return (START + timedelta(seconds=seconds)).isoformat()


def test_a_lap_is_cut_by_time_and_speed_becomes_distance():
    # 360 km/h is 100 m/s; one sample before the lap and one after it
    car = _timed(
        [
            {"date": _at(s), "speed": 360, "n_gear": 8, "brake": 0, "throttle": 100}
            for s in (-1, 0.5, 1.5, 2.5, 3.5)
        ]
    )
    location = _timed([{"date": _at(s), "x": s * 1000, "y": 0} for s in (0, 1, 2, 3)])
    samples = lap_samples(car, location, START, duration_s=3.0)
    assert [round(s["distance_m"]) for s in samples] == [50, 150, 250]
    assert [round(s["x_pos"]) for s in samples] == [500, 1500, 2500]
    assert samples[0]["gear"] == 8
    assert samples[0]["brake"] is False
    assert [s["sample_order"] for s in samples] == [0, 1, 2]


def test_a_lap_without_positions_keeps_its_car_data():
    car = _timed([{"date": _at(0.5), "speed": 100, "brake": 100}])
    sample = lap_samples(car, ([], []), START, duration_s=1.0)[0]
    assert sample["x_pos"] is None
    assert sample["brake"] is True


@pytest.mark.parametrize(("kind", "expected"), [("R", [1, 2, 3, 4]), ("Q", [3, 1, 4])])
def test_pick_laps_keeps_every_race_lap_but_only_the_fastest_quali_laps(kind, expected):
    laps = [
        {"lap_number": n, "date_start": _at(n * 100), "lap_duration": duration}
        for n, duration in ((1, 91.0), (2, 99.0), (3, 90.0), (4, 92.0))
    ]
    laps.append({"lap_number": 5, "date_start": None, "lap_duration": 80.0})
    laps.append({"lap_number": 6, "date_start": _at(600), "lap_duration": 70.0})
    chosen = pick_laps(laps, wanted={1, 2, 3, 4, 5}, session_type=kind)
    assert [lap["lap_number"] for lap in chosen] == expected


def test_store_session_writes_nothing_when_openf1_has_no_samples(monkeypatch):
    from ingestion import openf1_telemetry

    written = []
    monkeypatch.setattr(openf1_telemetry, "extract_session", lambda _k, _t: [])
    monkeypatch.setattr(
        openf1_telemetry, "load_telemetry", lambda rows, key: written.append(key)
    )

    assert openf1_telemetry.store_session(11428, "R") == 0
    assert written == []


def test_store_session_counts_laps_not_samples(monkeypatch):
    from ingestion import openf1_telemetry

    rows = [
        {"driver_number": 1, "lap_number": lap, "speed_kmh": 300}
        for lap in (5, 5, 5, 6, 6)
    ]
    written = []
    monkeypatch.setattr(openf1_telemetry, "extract_session", lambda _k, _t: rows)
    monkeypatch.setattr(
        openf1_telemetry, "load_telemetry", lambda r, key: written.append(len(r))
    )

    assert openf1_telemetry.store_session(11428, "R") == 2
    assert written == [5]
