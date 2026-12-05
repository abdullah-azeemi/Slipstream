import pandas as pd

from ingestion import repair_quali_segments as rq
from ingestion.fastf1_client import _segment_quali_laps


def test_changes_only_touches_laps_that_differ_and_exist():
    stored = {(1, 1): 1, (1, 2): 1, (1, 3): 2, (2, 1): None}
    fresh = {(1, 1): 1, (1, 2): 2, (1, 3): 3, (2, 1): 1, (9, 9): 3}
    assert rq.changes(stored, fresh) == {(1, 2): 2, (1, 3): 3, (2, 1): 1}


def test_drivers_per_segment_counts_timed_laps_and_files_unknown_under_q1():
    segments = {(1, 1): 1, (1, 2): 2, (2, 1): None, (2, 2): 3, (3, 1): 1}
    timed = {(1, 1), (1, 2), (2, 1), (2, 2)}  # (3, 1) has no time
    assert rq.drivers_per_segment(segments, timed) == {1: 2, 2: 1, 3: 1}


class _Laps:
    """Stands in for fastf1.core.Laps: only what _segment_quali_laps touches."""

    empty = False

    def __init__(self, parts=None, error=None):
        self.parts, self.error = parts, error

    def split_qualifying_sessions(self):
        if self.error:
            raise self.error
        return self.parts


def test_fastf1_segments_follow_split_qualifying_sessions():
    q1 = pd.DataFrame({"DriverNumber": ["1", "44"], "LapNumber": [2.0, 3.0]})
    q2 = pd.DataFrame({"DriverNumber": ["1", "44"], "LapNumber": [6.0, float("nan")]})
    laps = _Laps(parts=[q1, q2, None])  # Q3 cancelled
    assert _segment_quali_laps(laps) == {("1", 2): 1, ("44", 3): 1, ("1", 6): 2}


def test_fastf1_segments_empty_without_session_status():
    assert (
        _segment_quali_laps(
            _Laps(error=ValueError("Session status data is unavailable!"))
        )
        == {}
    )
    assert _segment_quali_laps(None) == {}
