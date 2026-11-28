from backend.analyst.checks import driver_warnings


def _laps(times: list[int | None]) -> list[dict]:
    return [
        {
            "lap_number": number,
            "lap_time_ms": time,
            "stint": 1,
            "compound": "SOFT",
            "tyre_life_laps": number,
        }
        for number, time in enumerate(times, 1)
    ]


def _codes(laps):
    return {w["code"] for w in driver_warnings("HAM", laps, total_laps=len(laps))}


def test_tyres_that_get_faster_after_fuel_correction_are_flagged():
    falling = [96000 - 200 * n for n in range(12)]
    assert _codes(_laps(falling)) == {"deg_negative_corrected"}


def test_missing_lap_times_are_flagged():
    steady = [95000 + 100 * n for n in range(12)]
    assert _codes(_laps(steady)) == set()
    assert _codes(_laps([None, *steady])) == {"lap_times_missing"}
