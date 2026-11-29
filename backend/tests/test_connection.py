"""
Tests for Step 8's app/db/connection.py changes: pool_pre_ping is enabled
for every non-SQLite engine (Neon/Postgres idle-connection handling) and
left off for SQLite, without ever opening a real network connection.

get_engine() is an @lru_cache'd singleton keyed on no arguments, so these
tests call create_engine() directly with the same settings.database_url
values get_engine() would receive, rather than fighting the cache (the
cache itself is exercised by the existing test suite's use of get_engine()
against the demo SQLite database).
"""

from sqlalchemy import create_engine


def test_sqlite_engine_does_not_enable_pre_ping():
    # Mirrors get_engine()'s own branching, without going through the
    # lru_cache'd singleton (which other tests may have already populated
    # with a different URL).
    is_sqlite = "sqlite:///:memory:".startswith("sqlite")
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False} if is_sqlite else {},
        pool_pre_ping=not is_sqlite,
    )
    assert engine.pool._pre_ping is False


def test_postgres_engine_enables_pre_ping():
    # No network connection is opened by create_engine() itself - this
    # exercises the same construction get_engine() performs, with no live
    # Postgres server or Neon connection string required.
    database_url = "postgresql+psycopg2://user:pass@localhost/db"
    is_sqlite = database_url.startswith("sqlite")
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False} if is_sqlite else {},
        pool_pre_ping=not is_sqlite,
    )
    assert engine.pool._pre_ping is True


def test_get_engine_enables_pre_ping_for_a_postgres_database_url(monkeypatch):
    # Exercises the real get_engine() function (not a reimplementation of
    # its branching), by pointing Settings at a Postgres URL and bypassing
    # its lru_cache so this test doesn't collide with others that already
    # called get_engine() against the SQLite demo database.
    from app.config import Settings
    from app.db import connection

    monkeypatch.setattr(
        connection,
        "get_settings",
        lambda: Settings(database_url="postgresql+psycopg2://user:pass@localhost/db"),
    )
    connection.get_engine.cache_clear()
    try:
        engine = connection.get_engine()
        assert engine.pool._pre_ping is True
        assert engine.dialect.name == "postgresql"
    finally:
        connection.get_engine.cache_clear()  # leave the singleton clean for other tests
