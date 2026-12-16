"""Tests for Step 6's app/core/result_validation.py."""

from app.core.query_executor import QueryResult
from app.core.result_validation import result_is_all_null


def test_zero_rows_is_not_all_null():
    # zero_rows (routes_query.py) already reports this case distinctly -
    # an empty result must not also be reported as all_null.
    result = QueryResult(columns=["total"], rows=[], row_count=0)
    assert result_is_all_null(result) is False


def test_a_single_null_aggregate_value_is_all_null():
    # SUM() over zero matching rows: SQL returns exactly one row with a
    # NULL value, not zero rows - this is the case this function exists
    # to catch.
    result = QueryResult(columns=["total"], rows=[{"total": None}], row_count=1)
    assert result_is_all_null(result) is True


def test_a_real_zero_from_count_is_not_all_null():
    # COUNT(*) over zero matching rows returns a real 0, not NULL - must
    # never be flagged.
    result = QueryResult(columns=["count"], rows=[{"count": 0}], row_count=1)
    assert result_is_all_null(result) is False


def test_multiple_rows_all_null_across_every_column():
    result = QueryResult(
        columns=["a", "b"],
        rows=[{"a": None, "b": None}, {"a": None, "b": None}],
        row_count=2,
    )
    assert result_is_all_null(result) is True


def test_one_non_null_value_among_many_rows_is_not_all_null():
    result = QueryResult(
        columns=["a", "b"],
        rows=[{"a": None, "b": None}, {"a": 1, "b": None}],
        row_count=2,
    )
    assert result_is_all_null(result) is False


def test_a_row_with_some_null_and_some_non_null_columns_is_not_all_null():
    result = QueryResult(
        columns=["name", "criticality"],
        rows=[{"name": "payments-api", "criticality": None}],
        row_count=1,
    )
    assert result_is_all_null(result) is False
