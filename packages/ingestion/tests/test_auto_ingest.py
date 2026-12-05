import pytest

from ingestion import auto_ingest
from ingestion.auto_ingest import sessions_for_event


@pytest.fixture(autouse=True)
def _no_telemetry_fill(monkeypatch):
    # .env may set files mode; keep run_once tests away from the real database.
    monkeypatch.setattr(auto_ingest.settings, "telemetry_storage_mode", "database")


def test_sessions_for_conventional_event():
    sessions = sessions_for_event({"event_format": "conventional"})

    assert [session_type for session_type, _ in sessions] == [
        "FP1",
        "FP2",
        "FP3",
        "Q",
        "R",
    ]


def test_sessions_for_sprint_event():
    sessions = sessions_for_event({"event_format": "sprint"})

    assert [session_type for session_type, _ in sessions] == [
        "FP1",
        "Q",
        "SQ",
        "SS",
        "R",
    ]


def test_main_writes_new_session_output(monkeypatch, tmp_path):
    output_file = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output_file))
    monkeypatch.setattr(auto_ingest, "run_once", lambda: True)

    auto_ingest.main()

    assert output_file.read_text() == "new_sessions=true\n"


def test_run_once_fails_when_completed_session_ingestion_fails(monkeypatch):
    class Result:
        def scalar(self):
            return True

    class Connection:
        closed = False
        statements = []

        def execute(self, statement, _params):
            self.statements.append(str(statement))
            return Result()

        def close(self):
            self.closed = True

        def execution_options(self, **_options):
            return self

    class Engine:
        def __init__(self):
            self.connection = Connection()
            self.disposed = False

        def connect(self):
            return self.connection

        def dispose(self):
            self.disposed = True

    engine = Engine()
    monkeypatch.setattr(auto_ingest, "create_engine", lambda _url: engine)
    monkeypatch.setattr(auto_ingest, "get_ingested_sessions", lambda _engine: set())
    monkeypatch.setattr(
        auto_ingest,
        "get_fastf1_schedule",
        lambda _year: [{"gp_name": "Test Grand Prix", "event_format": "conventional"}],
    )
    monkeypatch.setattr(
        auto_ingest, "sessions_for_event", lambda _event: [("R", False)]
    )
    monkeypatch.setattr(
        auto_ingest, "session_has_completed", lambda _year, _event, _session: True
    )
    monkeypatch.setattr(
        auto_ingest, "ingest_session", lambda _year, _gp, _session: False
    )

    with pytest.raises(RuntimeError, match="Failed to ingest 1 completed session"):
        auto_ingest.run_once()

    assert engine.connection.closed
    assert engine.disposed
    assert any("pg_advisory_unlock" in query for query in engine.connection.statements)


def test_run_once_does_not_fail_when_session_data_not_ready(monkeypatch):
    class Result:
        def scalar(self):
            return True

    class Connection:
        closed = False
        statements = []

        def execute(self, statement, _params):
            self.statements.append(str(statement))
            return Result()

        def close(self):
            self.closed = True

        def execution_options(self, **_options):
            return self

    class Engine:
        def __init__(self):
            self.connection = Connection()
            self.disposed = False

        def connect(self):
            return self.connection

        def dispose(self):
            self.disposed = True

    engine = Engine()
    monkeypatch.setattr(auto_ingest, "create_engine", lambda _url: engine)
    monkeypatch.setattr(auto_ingest, "get_ingested_sessions", lambda _engine: set())
    monkeypatch.setattr(
        auto_ingest,
        "get_fastf1_schedule",
        lambda _year: [{"gp_name": "Test Grand Prix", "event_format": "conventional"}],
    )
    monkeypatch.setattr(
        auto_ingest, "sessions_for_event", lambda _event: [("R", False)]
    )
    monkeypatch.setattr(
        auto_ingest, "session_has_completed", lambda _year, _event, _session: True
    )
    # Simulate session data not being ready (returns None)
    monkeypatch.setattr(
        auto_ingest, "ingest_session", lambda _year, _gp, _session: None
    )

    result = auto_ingest.run_once()
    assert result is False
    assert engine.connection.closed
    assert engine.disposed
    assert any("pg_advisory_unlock" in query for query in engine.connection.statements)


def test_ingest_session_handles_data_not_loaded(monkeypatch):
    class DataNotLoadedError(Exception):
        pass

    def fake_run_ingest(*args, **kwargs):
        raise DataNotLoadedError("The data you are trying to access has not been loaded yet.")

    monkeypatch.setattr("ingestion.ingest_session.ingest_session", fake_run_ingest)
    result = auto_ingest.ingest_session(2026, "United States Grand Prix", "R")
    assert result is None


def _stuck_run(monkeypatch, started):
    class Result:
        def scalar(self):
            return True

    class Connection:
        def execute(self, statement, _params):
            return Result()

        def close(self):
            pass

        def execution_options(self, **_options):
            return self

    class Engine:
        def connect(self):
            return Connection()

        def dispose(self):
            pass

    monkeypatch.setattr(auto_ingest, "create_engine", lambda _url: Engine())
    monkeypatch.setattr(auto_ingest, "get_ingested_sessions", lambda _e: set())
    monkeypatch.setattr(
        auto_ingest,
        "get_fastf1_schedule",
        lambda _y: [{"gp_name": "Old Grand Prix", "date_start": started}],
    )
    monkeypatch.setattr(auto_ingest, "sessions_for_event", lambda _e: [("R", False)])
    monkeypatch.setattr(auto_ingest, "session_has_completed", lambda *_a: True)
    monkeypatch.setattr(auto_ingest, "ingest_session", lambda *_a: None)


def test_run_once_fails_when_a_session_stays_not_ready_for_days(monkeypatch):
    from datetime import datetime, timedelta, timezone

    _stuck_run(monkeypatch, datetime.now(timezone.utc) - timedelta(days=10))
    try:
        auto_ingest.run_once()
        raise AssertionError("expected IngestStuckError")
    except auto_ingest.IngestStuckError as exc:
        assert "Old Grand Prix R" in str(exc)
        assert exc.new_sessions is False


def test_recent_not_ready_session_is_not_stuck(monkeypatch):
    from datetime import datetime, timedelta, timezone

    _stuck_run(monkeypatch, datetime.now(timezone.utc) - timedelta(days=2))
    assert auto_ingest.run_once() is False


def test_main_still_writes_output_when_stuck(monkeypatch, tmp_path):
    output_file = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output_file))

    def boom():
        raise auto_ingest.IngestStuckError(["2026 X R"], True)

    monkeypatch.setattr(auto_ingest, "run_once", boom)
    try:
        auto_ingest.main()
        raise AssertionError("expected IngestStuckError")
    except auto_ingest.IngestStuckError:
        pass
    assert output_file.read_text() == "new_sessions=true\n"


def test_run_once_reports_new_sessions_when_practice_purge_fails(monkeypatch):
    class Result:
        def scalar(self):
            return True

    class Connection:
        closed = False

        def execute(self, _statement, _params):
            return Result()

        def close(self):
            self.closed = True

        def execution_options(self, **_options):
            return self

    class Engine:
        connection = Connection()

        def connect(self):
            return self.connection

        def dispose(self):
            pass

    def failing_purge(_engine, _year, _gp):
        raise RuntimeError("foreign key violation")

    monkeypatch.setattr(auto_ingest, "create_engine", lambda _url: Engine())
    monkeypatch.setattr(auto_ingest, "get_ingested_sessions", lambda _engine: set())
    monkeypatch.setattr(
        auto_ingest,
        "get_fastf1_schedule",
        lambda _year: [{"gp_name": "Test Grand Prix", "event_format": "conventional"}],
    )
    monkeypatch.setattr(
        auto_ingest, "sessions_for_event", lambda _event: [("R", False)]
    )
    monkeypatch.setattr(
        auto_ingest, "session_has_completed", lambda _year, _event, _session: True
    )
    monkeypatch.setattr(
        auto_ingest, "ingest_session", lambda _year, _gp, _session: True
    )
    monkeypatch.setattr(auto_ingest, "purge_practice_sessions", failing_purge)

    assert auto_ingest.run_once() is True


def _missing(*names):
    return [
        {"session_key": i, "gp_name": name, "session_type": "R"}
        for i, name in enumerate(names)
    ]


def test_fill_missing_telemetry_keeps_going_after_a_failed_session(monkeypatch):
    from ingestion import openf1_telemetry

    stored = []

    def store(session_key, _session_type):
        if session_key == 0:
            raise openf1_telemetry.of1.OpenF1Error("timeout")
        stored.append(session_key)
        return 50

    monkeypatch.setattr(auto_ingest.settings, "telemetry_storage_mode", "files")
    monkeypatch.setattr(
        openf1_telemetry, "missing_sessions", lambda _y: _missing("Qatar", "Vegas")
    )
    monkeypatch.setattr(openf1_telemetry, "store_session", store)

    assert auto_ingest.fill_missing_telemetry(2026) == 1
    assert stored == [1]


def test_fill_missing_telemetry_stops_while_openf1_is_restricted(monkeypatch):
    from ingestion import openf1_telemetry

    calls = []

    def store(session_key, _session_type):
        calls.append(session_key)
        raise openf1_telemetry.of1.OpenF1Restricted("live session")

    monkeypatch.setattr(auto_ingest.settings, "telemetry_storage_mode", "files")
    monkeypatch.setattr(
        openf1_telemetry, "missing_sessions", lambda _y: _missing("Qatar", "Vegas")
    )
    monkeypatch.setattr(openf1_telemetry, "store_session", store)

    assert auto_ingest.fill_missing_telemetry(2026) == 0
    assert calls == [0]


def test_fill_missing_telemetry_never_writes_samples_into_postgres(monkeypatch):
    from ingestion import openf1_telemetry

    def fail(_year):
        raise AssertionError("must not look for sessions")

    monkeypatch.setattr(auto_ingest.settings, "telemetry_storage_mode", "database")
    monkeypatch.setattr(openf1_telemetry, "missing_sessions", fail)

    assert auto_ingest.fill_missing_telemetry(2026) == 0
