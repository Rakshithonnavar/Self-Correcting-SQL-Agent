"""
Tests for Step 7 (Phase 2)'s app/eval/report.py.

summarize()/format_report()/meets_threshold() are pure functions over
hand-built EvalOutcome values - no engine, no LLM, no Gemini quota spent
anywhere in this file.
"""

from typing import Any

import pytest

from app.eval.report import format_report, meets_threshold, outcome_to_dict, summarize
from app.eval.runner import EvalOutcome


def _outcome(**overrides: Any) -> EvalOutcome:
    defaults: dict[str, Any] = dict(
        case_id="case",
        question="a question",
        category="general",
        passed=True,
        generated_sql="SELECT 1",
        attempts=1,
        truncated=False,
        zero_rows=False,
        error=None,
        expected_row_count=1,
        actual_row_count=1,
        latency_seconds=1.0,
        mismatch_reason=None,
    )
    defaults.update(overrides)
    return EvalOutcome(**defaults)


def test_summarize_rejects_an_empty_outcome_list():
    with pytest.raises(ValueError, match="empty"):
        summarize([])


def test_summarize_computes_accuracy_and_counts():
    outcomes = [_outcome(passed=True), _outcome(passed=True), _outcome(passed=False)]
    report = summarize(outcomes)
    assert report.total == 3
    assert report.passed == 2
    assert report.accuracy == pytest.approx(2 / 3)
    assert report.failures == [outcomes[2]]


def test_summarize_computes_retry_and_error_rates():
    outcomes = [
        _outcome(attempts=1, error=None),
        _outcome(attempts=2, error=None),  # retried, but still succeeded
        _outcome(attempts=3, error="gave up", passed=False),
    ]
    report = summarize(outcomes)
    assert report.retry_rate == pytest.approx(2 / 3)  # two cases had attempts > 1
    assert report.error_rate == pytest.approx(1 / 3)  # one case exhausted every attempt
    assert report.avg_attempts == pytest.approx(2.0)


def test_summarize_computes_zero_rows_and_truncated_rates():
    outcomes = [
        _outcome(zero_rows=True, truncated=False),
        _outcome(zero_rows=False, truncated=True),
        _outcome(zero_rows=False, truncated=False),
    ]
    report = summarize(outcomes)
    assert report.zero_rows_rate == pytest.approx(1 / 3)
    assert report.truncated_rate == pytest.approx(1 / 3)


def test_summarize_computes_latency_stats():
    outcomes = [_outcome(latency_seconds=1.0), _outcome(latency_seconds=3.0)]
    report = summarize(outcomes)
    assert report.avg_latency_seconds == pytest.approx(2.0)
    assert report.max_latency_seconds == pytest.approx(3.0)


def test_summarize_breaks_down_by_category():
    outcomes = [
        _outcome(category="count", passed=True),
        _outcome(category="count", passed=False),
        _outcome(category="join", passed=True),
    ]
    report = summarize(outcomes)
    assert report.by_category["count"].total == 2
    assert report.by_category["count"].passed == 1
    assert report.by_category["count"].accuracy == pytest.approx(0.5)
    assert report.by_category["join"].total == 1
    assert report.by_category["join"].accuracy == pytest.approx(1.0)


def test_to_dict_rounds_floats_and_includes_failures():
    outcomes = [
        _outcome(case_id="ok", passed=True),
        _outcome(case_id="bad", passed=False, mismatch_reason="row values did not match"),
    ]
    as_dict = summarize(outcomes).to_dict()
    assert as_dict["total"] == 2
    assert as_dict["passed"] == 1
    assert as_dict["accuracy"] == 0.5
    assert len(as_dict["failures"]) == 1
    assert as_dict["failures"][0]["case_id"] == "bad"
    assert as_dict["failures"][0]["mismatch_reason"] == "row values did not match"


def test_outcome_to_dict_includes_every_field():
    outcome = _outcome(case_id="x", attempts=2, error="boom")
    as_dict = outcome_to_dict(outcome)
    assert as_dict["case_id"] == "x"
    assert as_dict["attempts"] == 2
    assert as_dict["error"] == "boom"


def test_meets_threshold_true_when_accuracy_is_at_or_above_the_bar():
    report = summarize([_outcome(passed=True), _outcome(passed=True)])
    assert meets_threshold(report, 1.0) is True
    assert meets_threshold(report, 0.5) is True


def test_meets_threshold_false_when_accuracy_is_below_the_bar():
    report = summarize([_outcome(passed=True), _outcome(passed=False)])
    assert meets_threshold(report, 0.8) is False


def test_format_report_includes_key_numbers_and_failure_detail():
    outcomes = [
        _outcome(case_id="ok_case", passed=True, category="count"),
        _outcome(
            case_id="bad_case",
            question="a tricky question",
            passed=False,
            category="edge_case",
            mismatch_reason="row values did not match the reference answer",
        ),
    ]
    text = format_report(summarize(outcomes))
    assert "Passed: 1/2" in text
    assert "count" in text
    assert "edge_case" in text
    assert "[bad_case] a tricky question" in text
    assert "row values did not match the reference answer" in text


def test_format_report_omits_failures_section_when_everything_passed():
    text = format_report(summarize([_outcome(passed=True)]))
    assert "Failures:" not in text
