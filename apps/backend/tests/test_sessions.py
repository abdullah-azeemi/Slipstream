"""Tests for the sessions endpoints."""

import pytest
from sqlalchemy import text


def test_list_sessions_returns_200(client, seed_session):
    response = client.get("/api/v1/sessions")
    assert response.status_code == 200


def test_list_sessions_returns_list(client, seed_session):
    data = client.get("/api/v1/sessions").get_json()
    assert isinstance(data, list)
    assert len(data) >= 1


def test_list_sessions_shape(client, seed_session):
    """Every session in the list must have these fields."""
    data = client.get("/api/v1/sessions").get_json()
    required_fields = {"session_key", "year", "gp_name", "session_type"}
    for session in data:
        assert required_fields.issubset(session.keys())


def test_get_session_returns_correct_data(client, seed_session):
    data = client.get(f"/api/v1/sessions/{seed_session}").get_json()
    assert data["session_key"] == seed_session
    assert data["gp_name"] == "Test Grand Prix"
    assert data["session_type"] == "Q"


def test_get_session_includes_drivers(client, seed_session):
    data = client.get(f"/api/v1/sessions/{seed_session}").get_json()
    assert "drivers" in data
    assert len(data["drivers"]) == 2
    abbreviations = {d["abbreviation"] for d in data["drivers"]}
    assert abbreviations == {"HAM", "RUS"}


def test_get_session_not_found(client):
    response = client.get("/api/v1/sessions/000000")
    assert response.status_code == 404


def test_list_sessions_reports_whether_laps_are_loaded(client, seed_session):
    """The telemetry picker hides sessions whose laps have not loaded yet."""
    data = client.get("/api/v1/sessions").get_json()
    assert all(isinstance(s["has_laps"], bool) for s in data)
    assert all(isinstance(s["has_telemetry"], bool) for s in data)


def test_list_sessions_includes_team_colour_keys(client, seed_session):
    """Weekend cards tint themselves with the winner's or pole sitter's team colour."""
    data = client.get("/api/v1/sessions").get_json()
    assert all("winner_team_colour" in s and "pole_team_colour" in s for s in data)


@pytest.fixture
def seed_race(db_engine, _create_tables):
    """A two-driver race: VER wins on medium then hard, NOR runs one stint."""
    with db_engine.begin() as conn:
        conn.execute(
            text("""
            INSERT INTO sessions (session_key, year, gp_name, country, session_type, session_name)
            VALUES (99998, 2024, 'Tyre Test Grand Prix', 'Testland', 'R', 'Race')
            ON CONFLICT (session_key) DO NOTHING
        """)
        )
        conn.execute(
            text("""
            INSERT INTO drivers (driver_number, session_key, full_name, abbreviation, team_name, team_colour)
            VALUES (1, 99998, 'Max Verstappen', 'VER', 'Red Bull Racing', '3671C6'),
                   (4, 99998, 'Lando Norris', 'NOR', 'McLaren', 'FF8000')
            ON CONFLICT DO NOTHING
        """)
        )
        conn.execute(
            text("""
            INSERT INTO lap_times (session_key, driver_number, lap_number, lap_time_ms,
                                   position, compound, deleted, recorded_at)
            VALUES (99998, 1, 1, 90000, 1, 'MEDIUM', false, NOW()),
                   (99998, 1, 2, 90000, 1, 'MEDIUM', false, NOW()),
                   (99998, 1, 3, 91000, 1, 'HARD', false, NOW()),
                   (99998, 4, 1, 90500, 2, 'HARD', false, NOW()),
                   (99998, 4, 2, 90500, 2, 'HARD', false, NOW()),
                   (99998, 4, 3, 90500, 2, 'HARD', false, NOW())
            ON CONFLICT DO NOTHING
        """)
        )
    yield 99998
    with db_engine.begin() as conn:
        for table in ("lap_times", "drivers", "sessions"):
            conn.execute(text(f"DELETE FROM {table} WHERE session_key = 99998"))


def test_list_sessions_gives_the_winners_tyre_run(client, seed_race):
    data = client.get("/api/v1/sessions").get_json()
    race = next(s for s in data if s["session_key"] == seed_race)
    assert race["winner_driver"] == "Max Verstappen"
    assert race["winner_team_colour"] == "3671C6"
    assert race["winner_compounds"] == ["MEDIUM", "HARD"]
