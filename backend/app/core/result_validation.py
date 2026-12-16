"""
Step 6: post-execution result validation.

A query can execute without error, return a non-empty row count, and
still convey no real answer - the classic example is an aggregate
(SUM/AVG/MIN/MAX) run over zero matching rows: SQL defines that as
returning exactly ONE row whose value is NULL, not zero rows. COUNT
behaves differently (and correctly) here - COUNT(*) and COUNT(col) over
zero matching rows return 0, a real number - so this only ever fires for
the aggregates where NULL is the database's actual, standard answer for
"nothing matched".

Today, routes_query.py's `zero_rows` flag is False for that case (row_
count is 1), so a caller sees {"row_count": 1, "rows": [{"total": null}]}
with no signal that nothing actually matched - indistinguishable, from
the outside, between "I computed this and it's genuinely null" and "I
found nothing, but didn't tell you that honestly". result_is_all_null()
below closes that specific, narrow gap.

This is deliberately the ONLY kind of result validation added here, and
it is deliberately narrow in a specific way worth spelling out. Step 6
(Phase 2) previously added a different kind of post-generation check:
rejecting a generated literal that didn't match one of a column's
sampled values. Step 7's eval harness showed that check caused more harm
than it prevented - it turned a question naming a value genuinely
absent from the data into a validation failure, burning every self-
correction retry on a query that was already correct (see
app.core.sql_safety's module docstring for the full story). That check
guessed at whether a VALUE was plausible. This one checks only SHAPE -
whether every value in the result is the single, unambiguous SQL marker
for "nothing here" - so there is no equivalent failure mode: a NULL is
a NULL regardless of what the question asked, there's nothing to guess
and nothing to get wrong by being too strict.

Consistent with that lesson, this module does exactly one thing: report
a fact about the result. It never raises, never blocks, and is never
wired into app.core.correction_loop's retry path - an all-NULL result is
still a fully valid, correctly-executed answer. Flagging it is purely
for transparency (surfaced to the API caller, same spirit as
`zero_rows`), never a reason to spend another self-correction attempt
re-asking the model the identical question.
"""

from __future__ import annotations

from app.core.query_executor import QueryResult


def result_is_all_null(result: QueryResult) -> bool:
    """True when `result` has at least one row and every value in every
    row is SQL NULL (Python None).

    Returns False for a zero-row result - that case is already reported
    distinctly by `zero_rows` (routes_query.py), and conflating the two
    would throw away the real distinction between "nothing matched" (0
    rows) and "something matched, but every value is NULL" (>=1 row,
    all None) - the second is the specific, informative case this
    function exists to catch.
    """
    if not result.rows:
        return False
    return all(value is None for row in result.rows for value in row.values())
