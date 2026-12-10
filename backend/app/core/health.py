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

RCA follow-up (found after this shipped): the header pill could show
"Connection failed" for a few seconds even though a query asked at the
same moment succeeded. root cause was NOT a stale pooled connection -
get_engine() (app/db/connection.py) already sets pool_pre_ping=True for
Postgres, and both this check and every query share that one engine, so
a dead pooled connection would be caught and replaced for both paths
identically. The real cause: this function made exactly one connection
attempt. A transient failure establishing a brand-new connection (e.g.
a slow/failed TCP handshake while Render/Neon's free tier resumes from
idle - something pre-ping, which only re-validates connections already
in the pool, can't help with) would report connected=False after a
single try, while a query clicked moments later - by which time the
transient had already passed - connected fine on its own first attempt.
_RETRY_ATTEMPTS below exists to absorb exactly that: one bounded retry,
with a short delay, before concluding the database is actually
unreachable.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

# One retry, after a short pause - enough to absorb a single transient
# connection hiccup (see this module's docstring) without meaningfully
# slowing down the check when the database is genuinely unreachable
# (worst case: two attempts plus one short delay, not an open-ended
# retry loop).
_RETRY_ATTEMPTS = 1
_RETRY_DELAY_SECONDS = 0.3


@dataclass
class DatabaseHealth:
    connected: bool
    database: str | None
    dialect: str
    latency_ms: float
    error: str | None = None


def _ping(engine: Engine) -> None:
    """Runs the actual "SELECT 1" round trip. Raises SQLAlchemyError (or a
    subclass) on any failure - check_database_health is the only caller,
    and it's the one that decides whether to retry or give up."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


def check_database_health(
    engine: Engine,
    retries: int = _RETRY_ATTEMPTS,
    retry_delay_seconds: float = _RETRY_DELAY_SECONDS,
) -> DatabaseHealth:
    """Runs a minimal round trip ("SELECT 1") against `engine` and reports
    the real outcome, retrying up to `retries` times (after a short pause
    each time) before concluding the database is unreachable. Never
    raises: a connection failure, after retries are exhausted, is
    reported as connected=False with a short, generic message (never the
    raw driver exception, which can embed host/port/DSN details) rather
    than propagated, since a health check's whole job is to describe a
    failure to the caller, not become one itself.

    `latency_ms` is always the real elapsed time across every attempt
    made (including any retries and the delay between them) - never just
    the final attempt's duration - so a caller can't mistake a
    retried-into-success check for one that was fast on the first try.
    """
    dialect = engine.dialect.name
    started = time.monotonic()
    attempt = 0
    while True:
        try:
            _ping(engine)
            return DatabaseHealth(
                connected=True,
                database=engine.url.database,
                dialect=dialect,
                latency_ms=(time.monotonic() - started) * 1000,
            )
        except SQLAlchemyError:
            if attempt >= retries:
                return DatabaseHealth(
                    connected=False,
                    database=engine.url.database,
                    dialect=dialect,
                    latency_ms=(time.monotonic() - started) * 1000,
                    error="Could not connect to the database.",
                )
            attempt += 1
            time.sleep(retry_delay_seconds)
