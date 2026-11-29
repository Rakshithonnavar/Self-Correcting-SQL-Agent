"""
Step 7 (Phase 1): the eval harness's grading engine.

An eval case pairs a natural-language question with a human-authored
"reference" SQL statement against the demo schema. Grading never compares
SQL text to SQL text — two queries that read completely differently can
be equally correct (a subquery vs a JOIN, `COUNT(id)` vs `COUNT(*)`), and
an LLM has no reason to phrase its SQL the way a human would. Instead,
both statements are actually executed against the same live database, and
their *results* are compared.

Pipeline fidelity: run_eval_case() calls the exact same sequence of steps
app/api/routes_query.py uses for a real request — schema introspection,
Step 3's table selection, Step 6's sample-value hints, then Step 4/5/6's
self-correcting generate-and-execute — rather than reimplementing or
simplifying any of it. An eval score is only meaningful if it reflects
what a real user actually gets back.

Result comparison (results_match / _row_value_set), stated plainly:
  - Column names and column order never matter — only the values do.
    This is deliberate: an LLM has no reason to name or order its output
    columns the way a reference query happens to, and penalizing that
    would be grading style, not correctness.
  - A row's values are compared as a *multiset* (a Counter), not a set,
    so a duplicate value is still required to appear twice — a row
    {"a": 1, "b": 1} is not accidentally equal to {"a": 1, "b": 2}.
  - Matching an actual row against an expected one is a *superset*
    check: the actual row may carry extra columns the expected row
    doesn't ask for (a model that adds a helpful COUNT(*) alongside the
    name a question asked for still passes), but every value the
    expected row needs must be present.
  - The number of rows must match exactly, and matching is one-to-one
    (a greedy first-fit, not a full maximum-bipartite-matching
    algorithm — more than sufficient for this project's small,
    low-ambiguity result sets, and simpler to read and verify than
    importing a matching library for it).
  - Values are normalized before comparing: None gets its own sentinel,
    distinct from the string "None"; bool/int/float are all routed
    through a 4-decimal-place float format, so 5, 5.0, and an AVG(...)
    that agrees to 4 decimal places but differs in trailing float noise
    all compare equal. Text compares exact-case (Step 6 already made
    exact-case matching the correct standard for this schema's
    categorical values, so an eval that case-folded would mask exactly
    the bug Step 6 exists to catch).

Known, deliberate limitations for Phase 1 (documented rather than
hidden): a reference query whose ORDER BY ... LIMIT N cuts off in the
middle of a tie is not a safe eval case (which row "should" be in the
top N becomes arbitrary) — the dataset in app/eval/dataset.py avoids
these on purpose rather than this module trying to detect them. Grading
a case never re-prompts the model itself; a case that exhausts every
correction attempt is graded as a fail with that error attached, exactly
once per case.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy.engine import Engine

from app.config import Settings
from app.core.correction_loop import generate_and_execute_with_correction
from app.core.llm_client import LLMClient
from app.core.query_executor import execute_query
from app.core.schema_introspector import get_schema_snapshot, populate_sample_values
from app.core.schema_selector import select_relevant_tables

_NULL_SENTINEL = "\x00NULL\x00"


@dataclass(frozen=True)
class EvalCase:
    """One eval question. `reference_sql` is trusted, human-authored SQL
    against the demo schema — it is executed directly (see
    compute_expected_rows), never through app.core.sql_safety's guardrail,
    because that guardrail exists to police untrusted, LLM-generated SQL,
    not SQL a developer wrote directly into this dataset."""

    id: str
    question: str
    reference_sql: str
    category: str = "general"
    notes: str = ""


@dataclass
class EvalOutcome:
    """One case's graded result. Field names deliberately mirror
    app.api.routes_query.QueryResponse (attempts, truncated, zero_rows) —
    this is the same pipeline, so the same vocabulary applies."""

    case_id: str
    question: str
    category: str
    passed: bool
    generated_sql: str
    attempts: int
    truncated: bool
    zero_rows: bool
    error: str | None
    expected_row_count: int
    actual_row_count: int
    latency_seconds: float
    mismatch_reason: str | None = None


def _normalize_value(value: object) -> str:
    if value is None:
        return _NULL_SENTINEL
    if isinstance(value, (bool, int, float)):
        return format(round(float(value), 4), ".4f")
    return str(value)


def _row_value_set(row: dict) -> Counter[str]:
    return Counter(_normalize_value(v) for v in row.values())


def _is_superset(actual: Counter[str], expected: Counter[str]) -> bool:
    return not (expected - actual)


def results_match(expected_rows: list[dict], actual_rows: list[dict]) -> bool:
    """See this module's docstring for the full comparison contract."""
    if len(expected_rows) != len(actual_rows):
        return False

    remaining = [_row_value_set(row) for row in actual_rows]
    for expected_row in expected_rows:
        expected_set = _row_value_set(expected_row)
        for index, actual_set in enumerate(remaining):
            if _is_superset(actual_set, expected_set):
                del remaining[index]
                break
        else:
            return False  # no remaining actual row covers this expected row
    return True


def compute_expected_rows(case: EvalCase, engine: Engine) -> list[dict]:
    """The ground truth for `case`: its own reference SQL, executed
    directly against the live engine (not through the agent pipeline),
    so the expected answer always reflects whatever data is actually
    seeded right now rather than a number frozen at dataset-authoring
    time."""
    return execute_query(case.reference_sql, engine).rows


def run_eval_case(
    case: EvalCase,
    engine: Engine,
    llm: LLMClient,
    settings: Settings,
) -> EvalOutcome:
    """Runs `case` through the real pipeline and grades it against
    compute_expected_rows(case, engine). Makes real LLM calls through
    `llm` — at least one, and up to settings.max_correction_attempts if
    the model needs correcting."""
    expected_rows = compute_expected_rows(case, engine)

    schema = get_schema_snapshot(engine)
    only_tables = select_relevant_tables(
        case.question, schema, max_tables=settings.schema_selection_max_tables
    )
    if settings.schema_sample_values_enabled:
        populate_sample_values(
            engine,
            schema,
            only_tables=only_tables,
            max_distinct=settings.schema_sample_values_max_distinct,
        )

    start = time.monotonic()
    outcome = generate_and_execute_with_correction(
        question=case.question,
        schema=schema,
        llm=llm,
        engine=engine,
        only_tables=only_tables,
        max_attempts=settings.max_correction_attempts,
        max_rows=settings.max_rows,
        timeout_seconds=settings.query_timeout_seconds,
    )
    latency_seconds = time.monotonic() - start

    if outcome.result is None:
        return EvalOutcome(
            case_id=case.id,
            question=case.question,
            category=case.category,
            passed=False,
            generated_sql=outcome.final_sql,
            attempts=outcome.attempt_count,
            truncated=False,
            zero_rows=False,
            error=outcome.error,
            expected_row_count=len(expected_rows),
            actual_row_count=0,
            latency_seconds=latency_seconds,
            mismatch_reason="agent could not produce a working query",
        )

    actual_rows = outcome.result.rows
    passed = results_match(expected_rows, actual_rows)
    mismatch_reason = None
    if not passed:
        mismatch_reason = (
            f"expected {len(expected_rows)} row(s), got {len(actual_rows)}"
            if len(expected_rows) != len(actual_rows)
            else "row values did not match the reference answer"
        )

    return EvalOutcome(
        case_id=case.id,
        question=case.question,
        category=case.category,
        passed=passed,
        generated_sql=outcome.final_sql,
        attempts=outcome.attempt_count,
        truncated=outcome.truncated,
        zero_rows=outcome.result.row_count == 0,
        error=None,
        expected_row_count=len(expected_rows),
        actual_row_count=len(actual_rows),
        latency_seconds=latency_seconds,
        mismatch_reason=mismatch_reason,
    )


def run_eval(
    cases: Sequence[EvalCase],
    engine: Engine,
    llm: LLMClient,
    settings: Settings,
) -> list[EvalOutcome]:
    """Runs every case in `cases` through run_eval_case(), in order.

    Deliberately sequential, not concurrent: Gemini's free tier enforces
    per-minute and per-day request caps (this project has already hit
    both — see the Step 5/6 handovers), and each case can itself issue
    several model calls via the correction loop. Running cases
    concurrently would only make hitting those caps more likely, for no
    benefit at this project's dataset size.
    """
    return [run_eval_case(case, engine, llm, settings) for case in cases]
