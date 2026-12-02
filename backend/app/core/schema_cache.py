"""
In-process TTL caches for schema introspection and sample-value hints.

Why this exists: against a networked database (Neon's hosted Postgres, in
this project's free-tier deployment), SQLAlchemy's inspector issues
several separate round trips per table - get_pk_constraint, get_columns,
get_foreign_keys - and populate_sample_values() issues one more
"SELECT DISTINCT ... LIMIT" round trip per low-cardinality text column.
None of that work depends on the question being asked, yet
app/api/routes_query.py was re-running all of it, sequentially, on every
single /query request - turning a few hundred milliseconds of per-round-
trip network latency into several real seconds of dead time on every
request, even two identical requests back to back. A database's
structure changes only when someone runs a migration, and a sample
value's practical freshness window is forgiving (it's a prompt hint for
the LLM, not a value the guardrails or the SQL itself depend on for
correctness), so both are safe to cache briefly instead of re-reading on
every request.

This is a plain in-process cache (a dict behind a lock), not Redis or any
external store: this project runs as a single process on a free-tier
host with no other instance to stay in sync with. If that ever changes,
this is the one module to replace - nothing outside it needs to know the
cache is in-process.

Correctness note: every cache here is keyed on the real SQLAlchemy Engine
*object* (used directly as a dict key, not its id() or repr()), so a
different engine - a test's isolated in-memory SQLite fixture, say - can
never read or evict another engine's cached entries, and the dict itself
holding a reference to each engine rules out an id()-reuse bug after an
old engine is garbage collected. A TTL, not an unbounded cache, keeps a
schema migration or changed data from being invisible forever: an entry
that outlives `ttl_seconds` is treated as absent and recomputed, exactly
once, by whichever request notices first.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, TypeVar

from sqlalchemy.engine import Engine

if TYPE_CHECKING:
    from app.core.schema_introspector import SchemaSnapshot

T = TypeVar("T")


@dataclass
class _Entry(Generic[T]):
    value: T
    expires_at: float


class SchemaStructureCache:
    """Caches get_schema_snapshot()'s result (tables, columns, foreign
    keys - never sample values, which have their own cache below) per
    engine, for `ttl_seconds`.

    `clock` defaults to time.monotonic and exists so tests can inject a
    fake, manually-advanced clock to prove TTL expiry deterministically,
    without a real sleep() making the suite slow or flaky.
    """

    def __init__(self, ttl_seconds: float, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._entries: dict[Engine, _Entry[SchemaSnapshot]] = {}
        self._lock = threading.Lock()

    def get(self, engine: Engine) -> SchemaSnapshot | None:
        with self._lock:
            entry = self._entries.get(engine)
            if entry is None or entry.expires_at < self._clock():
                return None
            return entry.value

    def set(self, engine: Engine, snapshot: SchemaSnapshot) -> None:
        with self._lock:
            self._entries[engine] = _Entry(
                value=snapshot, expires_at=self._clock() + self._ttl_seconds
            )

    def invalidate(self, engine: Engine) -> None:
        """Forces the next get() for this engine to miss, regardless of
        TTL - used by GET /schema's `?refresh=true` escape hatch so a
        migration doesn't have to wait out the TTL to become visible."""
        with self._lock:
            self._entries.pop(engine, None)


class SampleValueCache:
    """Caches one column's sample_values (or the fact that it has none -
    i.e. `None` is itself a valid, cacheable value) per
    (engine, table_name, column_name), for `ttl_seconds`.

    Keyed independently per column, not per request's `only_tables`
    subset: a column sampled while answering one question is reused by
    the next question that happens to touch the same table, not just an
    exact repeat of the same request.
    """

    def __init__(self, ttl_seconds: float, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._entries: dict[tuple[Engine, str, str], _Entry[list[str] | None]] = {}
        self._lock = threading.Lock()

    def get(
        self, engine: Engine, table_name: str, column_name: str
    ) -> tuple[bool, list[str] | None]:
        """Returns (hit, values). `hit=False` means "not cached, or
        expired - go query it", and callers must not read `values` (always
        None) in that case."""
        with self._lock:
            entry = self._entries.get((engine, table_name, column_name))
            if entry is None or entry.expires_at < self._clock():
                return False, None
            return True, entry.value

    def set(
        self, engine: Engine, table_name: str, column_name: str, values: list[str] | None
    ) -> None:
        with self._lock:
            self._entries[(engine, table_name, column_name)] = _Entry(
                value=values, expires_at=self._clock() + self._ttl_seconds
            )

    def invalidate_all(self, engine: Engine) -> None:
        """Drops every cached column for this engine - the sample-value
        counterpart to SchemaStructureCache.invalidate()."""
        with self._lock:
            for key in [k for k in self._entries if k[0] is engine]:
                del self._entries[key]
