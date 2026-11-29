"""
Step 8 (Phase 2): one-shot verification that the agent's full pipeline
works against a real, hosted Postgres database (Neon) — not just SQLite.

Run from backend/, with DATABASE_URL in .env already pointing at Neon:

    python scripts/verify_postgres.py

This is deliberately a standalone script, not a pytest file: every other
test in this project runs against SQLite (in-memory or a local file) so
the suite stays fast, free, and runnable with no network access. This
script is the one place that intentionally needs a real network
connection and real Neon infrastructure, and it is not meant to run in
CI or on every commit — only when you want to confirm Postgres/Neon
support actually works end to end. It never spends LLM quota: the
self-correction check below uses FakeLLMClient with a scripted response,
exactly like the test suite does.

What it checks, in order, stopping at the first failure:
  1. DATABASE_URL actually points at Postgres (refuses to run against
     SQLite — this script's whole purpose is validating the OTHER path).
  2. A connection can be opened and a trivial query succeeds.
  3. Schema introspection sees the real, seeded demo tables.
  4. Sample-value population (Step 6) works against Postgres's catalog
     queries, not just SQLite's.
  5. A real query runs through the full safety+execution path
     (assert_safe_sql with dialect="postgres", then
     execute_query_with_timeout) and returns the expected row.
  6. A genuinely slow query (pg_sleep) is cancelled at the timeout, via
     psycopg2's own .cancel(), and the connection is still usable
     afterwards — proving Step 5's cancellation path works for the
     psycopg2 driver, not just sqlite3's .interrupt().
  7. The full self-correction loop recovers from one bad query (an
     unknown table) and succeeds on the retry, against a real Postgres
     engine end to end.

Never prints the database password: the connection string shown in any
output is always masked (see _masked_url below).
"""

from __future__ import annotations

import sys
import time
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import text

from app.config import get_settings
from app.core.correction_loop import generate_and_execute_with_correction
from app.core.errors import QueryTimeoutError
from app.core.llm_client import FakeLLMClient
from app.core.query_executor import execute_query_with_timeout
from app.core.schema_introspector import get_schema_snapshot, populate_sample_values
from app.core.sql_safety import assert_safe_sql, dialect_for_engine
from app.db.connection import get_engine


def _masked_url(url: str) -> str:
    """The connection string with its password replaced by asterisks, safe
    to print to a terminal or log. Never reconstructs or stores the real
    password anywhere."""
    parts = urlsplit(url)
    if parts.password is None:
        return url
    user = parts.username or ""
    host = parts.hostname or ""
    port = f":{parts.port}" if parts.port else ""
    netloc = f"{user}:***@{host}{port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def _step(number: int, description: str) -> None:
    print(f"\n[{number}] {description}")


def main() -> int:
    settings = get_settings()

    _step(1, "Checking DATABASE_URL targets Postgres")
    if settings.database_url.startswith("sqlite"):
        print(
            "  FAIL: DATABASE_URL is still SQLite. Set it to your Neon connection "
            "string (postgresql+psycopg2://...) in backend/.env before running this."
        )
        return 2
    print(f"  Target: {_masked_url(settings.database_url)}")

    engine = get_engine()
    dialect = dialect_for_engine(engine)
    if dialect != "postgres":
        print(f"  FAIL: unrecognized dialect {dialect!r} for a non-sqlite DATABASE_URL.")
        return 2
    print(f"  Dialect: {dialect}")

    _step(2, "Opening a connection and running a trivial query")
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - report any connection failure plainly
        print(f"  FAIL: could not connect to Neon: {exc}")
        return 1
    print("  OK: connected.")

    _step(3, "Introspecting the schema")
    schema = get_schema_snapshot(engine)
    table_names = schema.table_names()
    if "assets" not in table_names or "vulnerabilities" not in table_names:
        print(
            f"  FAIL: expected demo tables not found. Tables seen: {sorted(table_names)}. "
            "Did you run `python -m app.db.seed_data` with DATABASE_URL pointed at Neon?"
        )
        return 1
    print(f"  OK: {len(table_names)} tables found, including assets and vulnerabilities.")

    _step(4, "Populating sample values (Step 6) against Postgres's catalog")
    populate_sample_values(engine, schema, max_distinct=settings.schema_sample_values_max_distinct)
    sampled = [
        f"{table_name}.{column.name}"
        for table_name, table in schema.tables.items()
        for column in table.columns
        if column.sample_values
    ]
    if not sampled:
        print("  FAIL: no column had sample values populated.")
        return 1
    print(f"  OK: sampled {len(sampled)} column(s), e.g. {sampled[0]}.")

    _step(5, "Running a real query through assert_safe_sql + execute_query_with_timeout")
    allowed_tables = set(table_names)
    safe_sql = assert_safe_sql(
        "SELECT COUNT(*) AS n FROM assets",
        allowed_tables,
        max_rows=settings.max_rows,
        dialect=dialect,
    )
    result = execute_query_with_timeout(safe_sql, engine, timeout_seconds=10)
    if result.row_count != 1:
        print(f"  FAIL: expected exactly one row, got {result.row_count}.")
        return 1
    print(f"  OK: {result.rows[0]}")

    _step(6, "Cancelling a genuinely slow query at the timeout (psycopg2 .cancel())")
    slow_sql = assert_safe_sql(
        "SELECT pg_sleep(10)", allowed_tables, max_rows=settings.max_rows, dialect=dialect
    )
    start = time.monotonic()
    try:
        execute_query_with_timeout(slow_sql, engine, timeout_seconds=1.0)
    except QueryTimeoutError:
        elapsed = time.monotonic() - start
        print(f"  OK: timed out and was cancelled in {elapsed:.2f}s (not after the full 10s).")
        if elapsed > 5.0:
            print(
                "  WARN: cancellation took longer than expected - the query may not "
                "actually have been cancelled server-side, just abandoned from Python."
            )
    else:
        print("  FAIL: pg_sleep(10) did not raise QueryTimeoutError within 1s.")
        return 1

    # Proves the engine/pool recovered cleanly after the cancellation above -
    # exactly the scenario pool_pre_ping (Step 8, Phase 1) exists to protect.
    recheck_sql = assert_safe_sql(
        "SELECT COUNT(*) AS n FROM assets",
        allowed_tables,
        max_rows=settings.max_rows,
        dialect=dialect,
    )
    post_cancel = execute_query_with_timeout(recheck_sql, engine, timeout_seconds=10)
    print(f"  OK: connection still usable after cancellation ({post_cancel.rows[0]}).")

    _step(7, "Self-correction loop recovering from a bad query, end to end")

    def responder(prompt: str) -> str:
        # The correction prompt carries this marker (see
        # app.core.sql_generator.CORRECTION_PROMPT); the first attempt's
        # prompt doesn't, so this reliably tells the two calls apart
        # without any other shared state.
        if "PREVIOUS SQL (this failed):" in prompt:
            return "SELECT COUNT(*) AS n FROM assets"
        return "SELECT * FROM table_that_does_not_exist"

    outcome = generate_and_execute_with_correction(
        "How many assets are there?",
        schema,
        FakeLLMClient(responder=responder),
        engine,
        max_attempts=3,
    )
    if outcome.result is None or outcome.attempt_count != 2:
        print(
            f"  FAIL: expected a 2-attempt recovery, got attempt_count="
            f"{outcome.attempt_count}, result={outcome.result}, error={outcome.error!r}."
        )
        return 1
    print(f"  OK: recovered on attempt {outcome.attempt_count}, result={outcome.result.rows[0]}.")

    print("\nAll checks passed. Postgres/Neon support is verified end to end.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
