"""
Single source of truth for the SQLAlchemy engine.

Every other module (schema introspector, query executor, seed script)
imports get_engine() from here instead of creating its own connection.
That is what lets Step 0's introspection, and everything built on top of
it, work unchanged whether DATABASE_URL points at local SQLite or a
hosted Postgres (Neon) instance.

Step 8 adds `pool_pre_ping=True` for every non-SQLite engine. Neon (and
serverless Postgres generally) suspends idle compute and can silently
close a pooled connection out from under us; without pre-ping, the next
request to grab that connection would fail with an opaque "server closed
the connection unexpectedly" instead of a clean retry. Pre-ping issues a
cheap "is this connection still alive" check before handing a pooled
connection to a caller and transparently reconnects if it isn't — a small,
well-established SQLAlchemy idiom for exactly this class of problem, not
a custom retry mechanism we'd have to maintain ourselves. SQLite needs
none of this (no network, no server-side idle suspension, and a single
file-backed connection pool), so its behavior is left exactly as it was.

Neon's connection strings already carry `sslmode=require` in the URL
itself, so no extra TLS configuration is needed here for that to apply.
"""

from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    is_sqlite = settings.database_url.startswith("sqlite")
    connect_args = {}
    if is_sqlite:
        # Needed for SQLite when the engine is shared across threads (FastAPI).
        connect_args = {"check_same_thread": False}
    return create_engine(
        settings.database_url,
        connect_args=connect_args,
        # Not SQLite: a hosted Postgres (Neon) connection can go stale while
        # idle in the pool, most commonly from the provider's own
        # serverless auto-suspend. Pre-ping catches that before it causes a
        # request failure, at the cost of one tiny "SELECT 1"-style check
        # per connection checkout.
        pool_pre_ping=not is_sqlite,
    )
