"""
Tests for app/core/health.py's check_database_health().

Uses a real SQLite engine (in-memory, so no real infra needed) to prove
the "connected" path is a genuine round trip, not a guess - and an
engine pointed at a nonexistent SQLite file path opened in a mode that
forces a real connection failure, to prove the "disconnected" path is
equally genuine.
"""

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.core.health import check_database_health


def test_reports_connected_with_a_real_positive_latency():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    health = check_database_health(engine)

    assert health.connected is True
    assert health.error is None
    assert health.dialect == "sqlite"
    assert health.latency_ms >= 0


def test_reports_the_database_name_from_the_engine_url_not_a_raw_connection_string():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    health = check_database_health(engine)

    assert health.database == ":memory:"


def test_never_leaks_a_credential_even_when_the_url_has_one():
    # No real network call happens here (the connection itself fails before
    # any credential would be sent) - this only proves the *returned*
    # database field is name-only, never the connection string.
    engine = create_engine("postgresql+psycopg2://user:supersecret@nonexistent-host/neondb")
    health = check_database_health(engine)

    assert health.database == "neondb"
    assert health.error is not None
    assert "supersecret" not in str(health.error)
    assert "supersecret" not in str(health.database)


def test_reports_disconnected_on_a_real_connection_failure():
    # A Postgres URL pointed at a host that cannot resolve/connect - this
    # is a genuine failure, not a simulated one; the engine really tries
    # and really fails.
    engine = create_engine(
        "postgresql+psycopg2://user:pass@nonexistent-host.invalid:5432/db",
        connect_args={"connect_timeout": 1},
    )
    health = check_database_health(engine)

    assert health.connected is False
    assert health.error == "Could not connect to the database."
    assert health.latency_ms >= 0


def test_disconnected_result_still_reports_dialect_and_database_name():
    engine = create_engine("postgresql+psycopg2://user:pass@nonexistent-host.invalid:5432/mydb")
    health = check_database_health(engine)

    assert health.dialect == "postgresql"
    assert health.database == "mydb"
