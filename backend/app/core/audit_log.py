"""
Step 5 (audit log): a structured, one-line-per-request record of every
query this agent ran.

Why a log line, not a database table: this agent introspects whatever
schema the connected database happens to have and shows it, verbatim, in
the UI's schema explorer and feeds it to the LLM for table selection. An
app-owned "audit_log" table added to that same database would show up
there too - polluting the very schema this project is designed to stay
agnostic about, and risking being selected as a candidate table by
app.core.schema_selector for an unrelated question. A dedicated,
structured log line sidesteps all of that: no migration, never a
candidate table, and visible wherever the app's other logs already are
(see app/logging_config.py for how these reach stdout - e.g. Render's log
viewer - at all).

What's recorded, and why: the question, the actual SQL that was executed
(or last attempted, if every attempt failed), the outcome, how many
attempts it took, row_count (when successful), and - specifically -
whether the *final* attempt was rejected by a safety guardrail
(`blocked_by_guardrail`) as distinct from a database execution error or a
timeout. That distinction is what a security review of this log would
actually look for: "did the guardrails do their job," not just "did the
query work." Query RESULTS (the actual row data) are deliberately never
logged - a record of what was asked and whether it was allowed does not
need to also become a second copy of the data it protects.

Performance: one dict construction and one json.dumps() call per
request - sub-millisecond, synchronous, no I/O beyond handing a string to
the already-configured stdout logging handler. A background queue or
async log shipper would be the right call under heavy sustained traffic;
it would be premature complexity for this project's scale and is left
as a known, documented simplification rather than silently engineered
around.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

_audit_logger = logging.getLogger("app.audit")
_fallback_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QueryAuditEvent:
    question: str
    sql: str
    outcome: str  # "success" | "failed" — never any other value, see log_query_audit_event
    attempt_count: int
    duration_ms: float
    row_count: int | None = None
    truncated: bool = False
    blocked_by_guardrail: bool = False
    error: str | None = None


def log_query_audit_event(event: QueryAuditEvent) -> None:
    """Writes one structured JSON line via the "app.audit" logger, at
    INFO level, so every query — successful or not — leaves exactly one
    record. Never raises: a logging failure must never take down the
    request it's trying to record. If serialization itself fails for any
    reason, the record is dropped and a warning is written to this
    module's own logger instead, so the failure is still visible without
    risking the response the caller is waiting for.
    """
    record = {
        "event": "query",
        # ISO 8601, UTC, explicit offset — unambiguous in a log viewer
        # read by humans across time zones, unlike a bare Unix timestamp.
        "timestamp": datetime.now(UTC).isoformat(),
        "question": event.question,
        "sql": event.sql,
        "outcome": event.outcome,
        "attempt_count": event.attempt_count,
        "duration_ms": round(event.duration_ms, 1),
        "row_count": event.row_count,
        "truncated": event.truncated,
        "blocked_by_guardrail": event.blocked_by_guardrail,
        "error": event.error,
    }
    try:
        _audit_logger.info(json.dumps(record, default=str))
    except Exception:  # pragma: no cover - defensive; must never break a request
        _fallback_logger.warning("Failed to write query audit event", exc_info=True)
