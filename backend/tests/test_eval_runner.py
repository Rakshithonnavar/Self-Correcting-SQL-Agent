"""
Tests for Step 7 (Phase 1)'s app/eval/runner.py.

Uses FakeLLMClient throughout, exactly like the rest of this suite - the
eval harness's own logic (comparison semantics, pipeline wiring, outcome
reporting) is unit-tested here without spending any real Gemini quota.
Running the harness against the real model is a separate, manual
verification step (see the handover notes), not something the automated
suite should ever do.
"""

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.core.llm_client import FakeLLMClient
from app.eval.dataset import EVAL_CASES, get_cases
from app.eval.runner import (
    EvalCase,
    compute_expected_rows,
    results_match,
    run_eval,
    run_eval_case,
)

# --- results_match -----------------------------------------------------


def test_matches_identical_rows():
    expected = [{"name": "payments-api"}]
    actual = [{"name": "payments-api"}]
    assert results_match(expected, actual) is True


def test_column_name_and_order_do_not_matter():
    expected = [{"name": "payments-api", "count": 3}]
    actual = [{"count": 3, "asset_name": "payments-api"}]
    assert results_match(expected, actual) is True


def test_actual_row_may_carry_an_extra_descriptive_column():
    # The model added a helpful COUNT(*) the question didn't strictly ask for.
    expected = [{"name": "identity-provider"}]
    actual = [{"name": "identity-provider", "critical_count": 5}]
    assert results_match(expected, actual) is True


def test_rejects_a_wrong_value():
    expected = [{"total": 20}]
    actual = [{"total": 19}]
    assert results_match(expected, actual) is False


def test_rejects_a_wrong_row_count():
    expected = [{"severity": "low"}, {"severity": "high"}]
    actual = [{"severity": "low"}]
    assert results_match(expected, actual) is False


def test_two_empty_results_match():
    # The zero_rows case: a reference query that legitimately returns
    # nothing must match an agent query that also legitimately returns
    # nothing, even though their SQL text looks nothing alike.
    assert results_match([], []) is True


def test_int_and_float_representations_of_the_same_number_match():
    assert results_match([{"n": 5}], [{"n": 5.0}]) is True


def test_avg_result_matches_within_four_decimal_places():
    expected = [{"avg": 5.405555555555555}]
    actual = [{"avg": 5.4056}]  # rounded differently by a different query shape
    assert results_match(expected, actual) is True


def test_none_is_distinct_from_the_string_none():
    assert results_match([{"x": None}], [{"x": "None"}]) is False


def test_duplicate_values_require_the_same_multiplicity():
    # {"a": 1, "b": 1} is not the same row as {"a": 1, "b": 2}, even
    # though both "contain a 1".
    expected = [{"a": 1, "b": 1}]
    actual = [{"a": 1, "b": 2}]
    assert results_match(expected, actual) is False


def test_matching_is_one_to_one_not_many_to_one():
    # Two expected rows that are each individually satisfiable by the
    # SAME single actual row must still fail - one actual row cannot
    # cover two expected rows.
    expected = [{"name": "a"}, {"name": "a"}]
    actual = [{"name": "a"}]
    assert results_match(expected, actual) is False


# --- compute_expected_rows + run_eval_case / run_eval -------------------


@pytest.fixture
def engine():
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with eng.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                "criticality TEXT)"
            )
        )
        rows = [
            (1, "asset-1", "low"),
            (2, "asset-2", "medium"),
            (3, "asset-3", "high"),
            (4, "asset-4", "high"),
        ]
        for row_id, name, crit in rows:
            conn.execute(
                text("INSERT INTO assets (id, name, criticality) VALUES (:id, :name, :crit)"),
                {"id": row_id, "name": name, "crit": crit},
            )
    return eng


def test_compute_expected_rows_runs_the_reference_sql_directly(engine):
    case = EvalCase(
        id="count_high",
        question="irrelevant for this test",
        reference_sql="SELECT COUNT(*) FROM assets WHERE criticality = 'high'",
    )
    rows = compute_expected_rows(case, engine)
    assert rows == [{"COUNT(*)": 2}]


def test_run_eval_case_passes_when_the_agent_matches_the_reference(engine):
    case = EvalCase(
        id="count_high",
        question="how many high criticality assets are there?",
        reference_sql="SELECT COUNT(*) FROM assets WHERE criticality = 'high'",
    )
    llm = FakeLLMClient(response="SELECT COUNT(*) FROM assets WHERE criticality = 'high'")

    outcome = run_eval_case(case, engine, llm, Settings())

    assert outcome.passed is True
    assert outcome.attempts == 1
    assert outcome.error is None
    assert outcome.expected_row_count == outcome.actual_row_count == 1


def test_run_eval_case_fails_and_explains_a_wrong_value(engine):
    case = EvalCase(
        id="count_high",
        question="how many high criticality assets are there?",
        reference_sql="SELECT COUNT(*) FROM assets WHERE criticality = 'high'",
    )
    # Valid SQL, valid value, but the WRONG value - a realistic model mistake.
    llm = FakeLLMClient(response="SELECT COUNT(*) FROM assets WHERE criticality = 'low'")

    outcome = run_eval_case(case, engine, llm, Settings())

    assert outcome.passed is False
    assert outcome.error is None  # it ran fine - it's just the wrong answer
    assert "did not match" in outcome.mismatch_reason


def test_run_eval_case_reports_the_error_when_every_attempt_fails(engine):
    case = EvalCase(
        id="broken",
        question="anything",
        reference_sql="SELECT COUNT(*) FROM assets",
    )
    llm = FakeLLMClient(response="SELECT * FROM table_that_does_not_exist")

    outcome = run_eval_case(case, engine, llm, Settings(max_correction_attempts=2))

    assert outcome.passed is False
    assert outcome.error is not None
    assert outcome.mismatch_reason == "agent could not produce a working query"
    assert outcome.attempts == 2


def test_run_eval_case_does_not_correct_a_bad_cased_literal(engine):
    """Step 7's eval harness is exactly what surfaced the problem with
    Step 6 (Phase 2)'s old known-value guardrail: app.core.sql_safety no
    longer rejects a literal absent from the sampled values, so a
    wrong-case literal is no longer caught and corrected within the eval
    run - it executes once, comes back with a mismatched (empty) answer,
    and the case is honestly recorded as failed rather than silently
    retried into a false pass."""
    case = EvalCase(
        id="count_high",
        question="how many high criticality assets are there?",
        reference_sql="SELECT COUNT(*) FROM assets WHERE criticality = 'high'",
    )
    llm = FakeLLMClient(response="SELECT COUNT(*) FROM assets WHERE criticality = 'High'")

    outcome = run_eval_case(case, engine, llm, Settings())

    assert outcome.passed is False
    assert outcome.attempts == 1


def test_run_eval_runs_every_case_in_order(engine):
    cases = [
        EvalCase(id="a", question="q1", reference_sql="SELECT COUNT(*) FROM assets"),
        EvalCase(id="b", question="q2", reference_sql="SELECT COUNT(*) FROM assets"),
    ]
    llm = FakeLLMClient(response="SELECT COUNT(*) FROM assets")

    outcomes = run_eval(cases, engine, llm, Settings())

    assert [o.case_id for o in outcomes] == ["a", "b"]
    assert all(o.passed for o in outcomes)


# --- dataset.get_cases ---------------------------------------------------


def test_get_cases_with_no_filter_returns_everything():
    assert get_cases() == EVAL_CASES


def test_get_cases_filters_to_the_requested_ids():
    subset = get_cases(["count_total_assets", "fixed_vulnerability_count"])
    assert [case.id for case in subset] == ["count_total_assets", "fixed_vulnerability_count"]


def test_get_cases_raises_on_an_unknown_id():
    with pytest.raises(KeyError, match="not_a_real_case"):
        get_cases(["count_total_assets", "not_a_real_case"])
