"""
Tests for app/core/audit_log.py.
"""

import json
import logging

import pytest

from app.core.audit_log import QueryAuditEvent, log_query_audit_event


def test_logs_one_json_line_with_every_field_for_a_successful_query(caplog):
    caplog.set_level(logging.INFO, logger="app.audit")

    log_query_audit_event(
        QueryAuditEvent(
            question="How many assets are there?",
            sql="SELECT COUNT(*) FROM assets LIMIT 101",
            outcome="success",
            attempt_count=1,
            duration_ms=123.456,
            row_count=5,
            truncated=False,
        )
    )

    assert len(caplog.records) == 1
    record = json.loads(caplog.records[0].message)

    assert record["event"] == "query"
    assert record["question"] == "How many assets are there?"
    assert record["sql"] == "SELECT COUNT(*) FROM assets LIMIT 101"
    assert record["outcome"] == "success"
    assert record["attempt_count"] == 1
    assert record["duration_ms"] == 123.5  # rounded to 1 decimal place
    assert record["row_count"] == 5
    assert record["truncated"] is False
    assert record["blocked_by_guardrail"] is False
    assert record["error"] is None
    # ISO 8601 with an explicit UTC offset, not a bare float/epoch value.
    assert "T" in record["timestamp"]
    assert record["timestamp"].endswith("+00:00")


def test_logs_a_blocked_query_with_the_guardrail_flag_and_no_row_count(caplog):
    caplog.set_level(logging.INFO, logger="app.audit")

    log_query_audit_event(
        QueryAuditEvent(
            question="Drop everything",
            sql="DROP TABLE assets",
            outcome="failed",
            attempt_count=3,
            duration_ms=45.0,
            blocked_by_guardrail=True,
            error="Only read-only SELECT statements are allowed.",
        )
    )

    record = json.loads(caplog.records[0].message)
    assert record["outcome"] == "failed"
    assert record["blocked_by_guardrail"] is True
    assert record["row_count"] is None
    assert record["error"] == "Only read-only SELECT statements are allowed."


def test_never_logs_row_data_only_metadata(caplog):
    # QueryAuditEvent has no field for row data at all — this is a
    # structural guarantee, not just a convention, but asserting it here
    # documents the intent directly against the logged output.
    caplog.set_level(logging.INFO, logger="app.audit")

    log_query_audit_event(
        QueryAuditEvent(
            question="List all secrets",
            sql="SELECT * FROM secrets LIMIT 101",
            outcome="success",
            attempt_count=1,
            duration_ms=10.0,
            row_count=2,
        )
    )

    record = json.loads(caplog.records[0].message)
    assert set(record.keys()) == {
        "event",
        "timestamp",
        "question",
        "sql",
        "outcome",
        "attempt_count",
        "duration_ms",
        "row_count",
        "truncated",
        "blocked_by_guardrail",
        "error",
    }


def test_never_raises_even_if_serialization_fails(caplog, monkeypatch):
    caplog.set_level(logging.WARNING)

    def _boom(*args, **kwargs):
        raise TypeError("simulated serialization failure")

    monkeypatch.setattr("app.core.audit_log.json.dumps", _boom)

    # Must not raise — a logging failure must never break the request
    # it's trying to record.
    log_query_audit_event(
        QueryAuditEvent(
            question="anything",
            sql="SELECT 1",
            outcome="success",
            attempt_count=1,
            duration_ms=1.0,
        )
    )

    assert any("Failed to write query audit event" in r.message for r in caplog.records)


@pytest.mark.parametrize("outcome", ["success", "failed"])
def test_accepts_both_documented_outcome_values(caplog, outcome):
    caplog.set_level(logging.INFO, logger="app.audit")
    log_query_audit_event(
        QueryAuditEvent(
            question="q", sql="SELECT 1", outcome=outcome, attempt_count=1, duration_ms=1.0
        )
    )
    assert json.loads(caplog.records[0].message)["outcome"] == outcome
