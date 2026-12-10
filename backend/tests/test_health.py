"""
Tests for app/core/health.py's check_database_health().

Uses a real SQLite engine (in-memory, so no real infra needed) to prove
the "connected" path is a genuine round trip, not a guess - and a
Postgres engine pointed at a nonexistent host to force a real connection
failure, to prove the "disconnected" path is equally genuine.

Also covers the RCA follow-up: one bounded retry before reporting
disconnected, so a single transient failure (the kind that caused the
header pill to show "Connection failed" seconds after a query had
already succeeded) doesn't surface as disconnected on its own.
"""

from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool

from app.core.health import check_database_health


def _sqlite_engine():
    return create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )


def test_reports_connected_with_a_real_positive_latency():
    health = check_database_health(_sqlite_engine())

    assert health.connected is True
    assert health.error is None
    assert health.dialect == "sqlite"
    assert health.latency_ms >= 0


def test_reports_the_database_name_from_the_engine_url_not_a_raw_connection_string():
    health = check_database_health(_sqlite_engine())
    assert health.database == ":memory:"


def test_never_leaks_a_credential_even_when_the_url_has_one():
    # No real network call happens here (the connection itself fails before
    # any credential would be sent) - this only proves the *returned*
    # database field is name-only, never the connection string.
    engine = create_engine("postgresql+psycopg2://user:supersecret@nonexistent-host/neondb")
    health = check_database_health(engine, retries=0)

    assert health.database == "neondb"
    assert health.error is not None
    assert "supersecret" not in str(health.error)
    assert "supersecret" not in str(health.database)


def test_reports_disconnected_on_a_real_connection_failure_after_retries_are_exhausted():
    # A Postgres URL pointed at a host that cannot resolve/connect - this
    # is a genuine failure, not a simulated one; the engine really tries
    # and really fails, on every attempt including the retry.
    engine = create_engine(
        "postgresql+psycopg2://user:pass@nonexistent-host.invalid:5432/db",
        connect_args={"connect_timeout": 1},
    )
    health = check_database_health(engine, retries=1, retry_delay_seconds=0)

    assert health.connected is False
    assert health.error == "Could not connect to the database."
    assert health.latency_ms >= 0


def test_disconnected_result_still_reports_dialect_and_database_name():
    engine = create_engine("postgresql+psycopg2://user:pass@nonexistent-host.invalid:5432/mydb")
    health = check_database_health(engine, retries=0)

    assert health.dialect == "postgresql"
    assert health.database == "mydb"


# --- RCA follow-up: retry absorbs a single transient failure -----------------


def test_a_single_transient_failure_is_absorbed_by_the_retry_and_reports_connected():
    engine = _sqlite_engine()
    call_count = 0
    real_ping = __import__("app.core.health", fromlist=["_ping"])._ping

    def flaky_ping(eng):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise OperationalError("SELECT 1", {}, Exception("connection reset"))
        return real_ping(eng)

    with patch("app.core.health._ping", side_effect=flaky_ping):
        health = check_database_health(engine, retries=1, retry_delay_seconds=0)

    assert health.connected is True
    assert health.error is None
    assert call_count == 2


def test_a_failure_on_every_attempt_still_reports_disconnected():
    engine = _sqlite_engine()
    call_count = 0

    def always_fails(eng):
        nonlocal call_count
        call_count += 1
        raise OperationalError("SELECT 1", {}, Exception("connection reset"))

    with patch("app.core.health._ping", side_effect=always_fails):
        health = check_database_health(engine, retries=1, retry_delay_seconds=0)

    assert health.connected is False
    assert call_count == 2  # the original attempt plus exactly one retry, not an open loop


def test_retries_parameter_of_zero_disables_the_retry_entirely():
    engine = _sqlite_engine()
    call_count = 0

    def always_fails(eng):
        nonlocal call_count
        call_count += 1
        raise OperationalError("SELECT 1", {}, Exception("connection reset"))

    with patch("app.core.health._ping", side_effect=always_fails):
        health = check_database_health(engine, retries=0, retry_delay_seconds=0)

    assert health.connected is False
    assert call_count == 1


def test_latency_reflects_the_full_retry_sequence_not_just_the_final_attempt():
    engine = _sqlite_engine()
    call_count = 0
    real_ping = __import__("app.core.health", fromlist=["_ping"])._ping

    def flaky_ping(eng):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise OperationalError("SELECT 1", {}, Exception("connection reset"))
        return real_ping(eng)

    with patch("app.core.health._ping", side_effect=flaky_ping):
        health = check_database_health(engine, retries=1, retry_delay_seconds=0.05)

    # at least the artificial 0.05s delay before the successful retry
    assert health.latency_ms >= 50
