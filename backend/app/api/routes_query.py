"""
POST /query — the text-to-SQL endpoint.

Step 2 gave this a naive, no-retry version: question in, SQL out, SQL
executed, result (or error) back.

Step 3 added smart schema selection (app/core/schema_selector.py), so the
LLM sees only the tables relevant to the question, plus anything directly
joined to them, instead of the full schema on every call — and a guard
against an empty schema, raised before the LLM is ever called.

Step 4 replaces the "run it once" execution with
app.core.correction_loop.generate_and_execute_with_correction(): a failing
or unsafe query is fed back to the model, with its exact error, for up to
settings.max_correction_attempts tries. Schema introspection and table
selection still happen once per request here, not once per attempt — only
the correction loop's internal retries regenerate the SQL itself.

Step 5 passes settings.max_rows and settings.query_timeout_seconds into
that same call: the correction loop now validates the generated SQL
(single read-only SELECT, only known tables), caps how many rows come
back, and cancels a query that runs too long — all enforced on every
attempt, not just the first. The response's `truncated` field tells the
caller when more rows existed than settings.max_rows allows back.

Step 6 (Phase 1) calls populate_sample_values() right after table
selection, so the schema shown to the model for the *selected* tables
carries each low-cardinality text column's real distinct values (e.g.
severity's actual 'critical', not a guessed 'Critical'). This runs once
per request, before the correction loop starts, so every attempt -
including retries - sees the same hints.

Step 6 (Phase 2) adds the other half of that fix: app.core.sql_safety now
rejects a generated literal that doesn't match one of those sampled
values (so a stray 'Critical' is corrected the same way a bad table name
is, rather than silently matching nothing), and this route reports
`zero_rows` whenever a *successful* query came back with no rows at all.
zero_rows is not itself an error - a question can legitimately have no
matching data - it's a hint to a human or a future eval harness that this
particular answer is worth a second look, since an empty result is also
exactly what an unnoticed value or filter mismatch looks like from the
outside.

Error handling: get_schema_snapshot() and the correction loop can raise
EmptySchemaError, LLMError subclasses (quota exceeded, auth failure,
provider unavailable, empty response), or SQLGenerationError. None of
those are caught here — they propagate to the handlers registered in
app/api/errors.py, which turn each into the right HTTP status and a
client-safe JSON body. Catching them per-route would mean duplicating
that mapping in every endpoint that calls the LLM.

A query that still fails after every correction attempt is NOT raised as
an HTTP error: it's reported in the response body's `error` field with a
200 status, exactly as a single failing query was reported before Step 4
existed. The `attempts` field tells the caller how many tries it took (1
means it worked first try; anything higher means self-correction kicked
in).

Step 9 Phase 2 adds `trace`: a real, measured record of what this request
actually did, for the UI's execution-trace panel. Every stage in it is
timed with time.monotonic() around the real call - schema introspection,
table selection, sample-value population, and (from
correction_loop.CorrectionAttempt, which times each attempt itself) every
generate/validate/execute attempt - and nothing is added, estimated, or
reshaped afterward. Sample-value population only appears when
settings.schema_sample_values_enabled is True, because that's the only
case where it actually ran; a stage the request didn't perform is simply
absent from the list; this project's own design principle (never show
fabricated status or trace data) rules out a disabled/zero placeholder
entry instead.

Step 9 Phase 2 (performance tuning, same phase) adds caching to the two
most expensive pre-loop stages: schema_introspection and
sample_value_population now go through
app.core.schema_introspector.get_schema_snapshot_cached() and
populate_sample_values_cached() (see app/core/schema_cache.py), instead of
always re-reading the live database. Against a hosted database, that was
costing several real seconds on every single request - identical
back-to-back requests included - for work that only changes when someone
runs a migration. Each stage's `cached` flag tells the caller honestly
whether THIS request's copy of that stage came from cache or from a live
read; it is never guessed, only ever set from the real
get_schema_snapshot_cached()/populate_sample_values_cached() return value.
table_selection has no cache at all (it's in-memory string matching
against the already-loaded schema, already cheap enough that caching it
would add more overhead than it saves), so its `cached` is always False.

Step 5 (audit log follow-up) adds one call to
app.core.audit_log.log_query_audit_event() on every outcome, success or
not — see that module's own docstring for what's recorded, why it's a
structured log line rather than a database table, and why query results
themselves are deliberately excluded. `duration_ms` reuses
trace.total_duration_ms rather than re-measuring, so the audit record and
the trace the user sees always agree on how long the request took.

Step 6 (result validation follow-up) adds `all_null` to the response: True
when the query succeeded, returned at least one row, and every value in
every row was SQL NULL - the case where an aggregate (SUM/AVG/MIN/MAX)
ran over zero matching rows and SQL's own semantics made that a NULL, not
a missing row, so `zero_rows` (row_count == 0) can't catch it. See
app.core.result_validation's module docstring for why this is the only
kind of result validation added, and why it's deliberately NOT retried or
treated as a failure - same spirit as `zero_rows`, purely for the
caller's transparency.

Step 11 adds rate limiting ahead of everything else in this file: the
`dependencies=[Depends(enforce_query_rate_limit)]` below runs before
run_query()'s own body, so a caller over any of app.core.rate_limiter's
three limits gets a 429 (via RateLimitExceededError -> app/api/errors.py)
without this route's schema introspection, table selection, or the LLM
ever being reached — a blocked question costs this app nothing beyond the
limiter's own O(1) check. See app/core/rate_limiter.py's module docstring
for what each limit protects and why; see app/config.py's
rate_limit_per_ip_per_minute / rate_limit_per_ip_per_day /
rate_limit_global_per_day / rate_limit_trust_forwarded_for for how to
tune or retarget it without touching code.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.engine import Engine

from app.config import Settings, get_settings
from app.core.audit_log import QueryAuditEvent, log_query_audit_event
from app.core.correction_loop import CorrectionAttempt, generate_and_execute_with_correction
from app.core.errors import EmptySchemaError, RateLimitExceededError
from app.core.llm_client import LLMClient
from app.core.rate_limiter import QueryRateLimiter
from app.core.result_validation import result_is_all_null
from app.core.schema_cache import SampleValueCache, SchemaStructureCache
from app.core.schema_introspector import get_schema_snapshot_cached, populate_sample_values_cached
from app.core.schema_selector import select_relevant_tables
from app.db.connection import get_engine
from app.dependencies import (
    get_llm_client,
    get_query_rate_limiter,
    get_sample_value_cache,
    get_schema_structure_cache,
)

router = APIRouter()


def _client_ip(request: Request, settings: Settings) -> str:
    """The IP app.core.rate_limiter.QueryRateLimiter should count this
    request against. Only trusts the X-Forwarded-For header when
    settings.rate_limit_trust_forwarded_for is explicitly on (see that
    setting's own docstring in app/config.py for why this must stay off
    unless the deployment genuinely guarantees the header is real) -
    otherwise, falls back to the raw TCP peer address FastAPI itself saw,
    which a caller cannot forge over the network.

    When trusted, this reads the RIGHTMOST entry of X-Forwarded-For, not
    the leftmost. The header reads "client, proxy1, proxy2, ..." where
    each hop APPENDS the address it saw the request come from; Render's
    own edge proxy is the only hop between the public internet and this
    process, so the entry IT appended - the last one - is the one hop we
    can actually trust, and it names the real visitor. Any entries to its
    left are exactly as trustworthy as a Host header: whatever the
    original caller typed, including a fabricated "client" segment aimed
    at making every request look like a different IP to dodge the
    limiter entirely. Only a single trusted hop is assumed here (true for
    this deployment); a chain of several trusted proxies would need to
    count further back from the right, not switch to the left."""
    if settings.rate_limit_trust_forwarded_for:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def enforce_query_rate_limit(
    request: Request,
    settings: Settings = Depends(get_settings),
    limiter: QueryRateLimiter = Depends(get_query_rate_limiter),
) -> None:
    """FastAPI dependency wired into POST /query only (see the router
    decorator below) - GET /health and GET /schema are deliberately never
    rate-limited, so the frontend's health-check polling (app.core.health)
    can never itself be throttled into reporting a false disconnect."""
    result = limiter.check(_client_ip(request, settings))
    if not result.allowed:
        raise RateLimitExceededError(
            f"Rate limit exceeded: {result.reason}",
            reason=result.reason,
            retry_after_seconds=result.retry_after_seconds,
        )


class QueryRequest(BaseModel):
    question: str


class StageTrace(BaseModel):
    """One pre-loop pipeline stage's real, measured cost. `name` is one of
    "schema_introspection", "table_selection", or "sample_value_population" -
    plain, literal labels for what actually ran, not a reframing of it.
    `cached` is True only when this exact stage, this exact request, was
    served from app.core.schema_cache instead of reading the database -
    table_selection is never cached, so it is always False there."""

    name: str
    duration_ms: float
    cached: bool = False


class AttemptTrace(BaseModel):
    """One correction-loop attempt, mirroring
    core.correction_loop.CorrectionAttempt exactly - this route does not
    add anything beyond what that dataclass already measured. `stage` is
    "success" or whichever guardrail/execution stage actually failed
    ("validation", "execution", "timeout"); `error` is the real message fed
    back to the model, or None when this attempt succeeded."""

    attempt_number: int
    stage: str
    duration_ms: float
    error: str | None = None


class ExecutionTrace(BaseModel):
    """The full, real record of one request's pipeline run. `stages` holds
    the pre-loop work (schema introspection, table selection, sample-value
    population); `attempts` holds the correction loop's own attempts, in
    order. `total_duration_ms` is the measured wall-clock span of the
    entire handler, not a sum of the parts (LLM calls inside the loop are
    real time too, and this way the total always matches what the caller
    actually waited for)."""

    stages: list[StageTrace] = []
    attempts: list[AttemptTrace] = []
    total_duration_ms: float


class QueryResponse(BaseModel):
    question: str
    sql: str
    columns: list[str] = []
    rows: list[dict] = []
    row_count: int = 0
    error: str | None = None
    attempts: int = 1
    truncated: bool = False
    zero_rows: bool = False
    all_null: bool = False
    trace: ExecutionTrace


@dataclass
class _Timer:
    """Tiny helper so each pre-loop stage is timed the same way: a `with`
    block that appends one real StageTrace on exit. Kept local to this
    module - it has nothing to do with the correction loop's own per-
    attempt timing, which correction_loop.py does itself.

    `cached` starts False and is only ever flipped to True by the code
    inside the `with` block itself, from the real cache wrapper's return
    value (`with _Timer(...) as stage: schema, stage.cached = ...`) - this
    object never decides on its own whether a stage was cached."""

    name: str
    stages: list[StageTrace]
    cached: bool = False
    _started: float = 0.0

    def __enter__(self) -> _Timer:
        self._started = time.monotonic()
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.stages.append(
            StageTrace(
                name=self.name,
                duration_ms=(time.monotonic() - self._started) * 1000,
                cached=self.cached,
            )
        )


def _attempt_trace(attempt: CorrectionAttempt) -> AttemptTrace:
    return AttemptTrace(
        attempt_number=attempt.attempt_number,
        stage=attempt.stage,
        duration_ms=attempt.duration_ms,
        error=attempt.error,
    )


@router.post(
    "/query", response_model=QueryResponse, dependencies=[Depends(enforce_query_rate_limit)]
)
def run_query(
    request: QueryRequest,
    engine: Engine = Depends(get_engine),
    llm: LLMClient = Depends(get_llm_client),
    settings: Settings = Depends(get_settings),
    schema_cache: SchemaStructureCache = Depends(get_schema_structure_cache),
    sample_cache: SampleValueCache = Depends(get_sample_value_cache),
) -> QueryResponse:
    request_started = time.monotonic()
    stages: list[StageTrace] = []

    with _Timer("schema_introspection", stages) as stage:
        schema, stage.cached = get_schema_snapshot_cached(engine, schema_cache)
    if not schema.table_names():
        raise EmptySchemaError(
            "The connected database has no tables. Seed or migrate it before querying."
        )

    with _Timer("table_selection", stages):
        only_tables = select_relevant_tables(
            request.question, schema, max_tables=settings.schema_selection_max_tables
        )

    if settings.schema_sample_values_enabled:
        with _Timer("sample_value_population", stages) as stage:
            stage.cached = populate_sample_values_cached(
                engine,
                schema,
                sample_cache,
                only_tables=only_tables,
                max_distinct=settings.schema_sample_values_max_distinct,
            )

    outcome = generate_and_execute_with_correction(
        question=request.question,
        schema=schema,
        llm=llm,
        engine=engine,
        only_tables=only_tables,
        max_attempts=settings.max_correction_attempts,
        max_rows=settings.max_rows,
        timeout_seconds=settings.query_timeout_seconds,
    )

    trace = ExecutionTrace(
        stages=stages,
        attempts=[_attempt_trace(attempt) for attempt in outcome.attempts],
        total_duration_ms=(time.monotonic() - request_started) * 1000,
    )

    if outcome.result is None:
        last_attempt = outcome.attempts[-1] if outcome.attempts else None
        log_query_audit_event(
            QueryAuditEvent(
                question=request.question,
                sql=outcome.final_sql,
                outcome="failed",
                attempt_count=outcome.attempt_count,
                duration_ms=trace.total_duration_ms,
                blocked_by_guardrail=bool(last_attempt and last_attempt.stage == "validation"),
                error=outcome.error,
            )
        )
        return QueryResponse(
            question=request.question,
            sql=outcome.final_sql,
            error=outcome.error,
            attempts=outcome.attempt_count,
            trace=trace,
        )

    log_query_audit_event(
        QueryAuditEvent(
            question=request.question,
            sql=outcome.final_sql,
            outcome="success",
            attempt_count=outcome.attempt_count,
            duration_ms=trace.total_duration_ms,
            row_count=outcome.result.row_count,
            truncated=outcome.truncated,
        )
    )
    return QueryResponse(
        question=request.question,
        sql=outcome.final_sql,
        columns=outcome.result.columns,
        rows=outcome.result.rows,
        row_count=outcome.result.row_count,
        attempts=outcome.attempt_count,
        truncated=outcome.truncated,
        zero_rows=outcome.result.row_count == 0,
        all_null=result_is_all_null(outcome.result),
        trace=trace,
    )
