"""
Step 10: a real, measured database health check.

GET /health in app/main.py always returns {"status": "ok"} - it only
proves the FastAPI process itself is up, nothing about the database
behind it. check_database_health() actually runs "SELECT 1" against the
live engine and times it with time.monotonic(), the same honesty
standard the execution trace (Step 9 Phase 2) holds every other
measurement in this app to: a status the frontend shows must come from
a real probe made on this request, never inferred from a previous
request's success or a cached value.

The database name returned here comes straight from the engine's own
URL object, never the raw connection string - engine.url.database is
just the database name (or, for SQLite, the file path); SQLAlchemy
already keeps the password out of that attribute entirely, so there is
no credential to accidentally leak through this path. Verified directly
against both a SQLite and a Postgres connection URL before relying on
it here, rather than assumed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError


@dataclass
class DatabaseHealth:
    connected: bool
    database: str | None
    dialect: str
    latency_ms: float
    error: str | None = None


def check_database_health(engine: Engine) -> DatabaseHealth:
    """Runs a minimal round trip ("SELECT 1") against `engine` and reports
    the real outcome. Never raises: a connection failure is reported as
    connected=False with a short, generic message (never the raw driver
    exception, which can embed host/port/DSN details) rather than
    propagated, since a health check's whole job is to describe a
    failure to the caller, not become one itself.
    """
    dialect = engine.dialect.name
    started = time.monotonic()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return DatabaseHealth(
            connected=True,
            database=engine.url.database,
            dialect=dialect,
            latency_ms=(time.monotonic() - started) * 1000,
        )
    except SQLAlchemyError:
        return DatabaseHealth(
            connected=False,
            database=engine.url.database,
            dialect=dialect,
            latency_ms=(time.monotonic() - started) * 1000,
            error="Could not connect to the database.",
        )
