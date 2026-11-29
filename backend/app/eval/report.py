"""
Step 7 (Phase 2): turns a list of EvalOutcome into an aggregate report.

summarize() never re-runs anything or touches the database or the LLM —
it's a pure function over whatever run_eval() already produced, which is
what makes it cheap to test (tests/test_eval_report.py exercises it
entirely with hand-built EvalOutcome values, no FakeLLMClient needed) and
safe to call as many times as useful (e.g. on a previously-saved JSON
report) without spending any more Gemini quota.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from app.eval.runner import EvalOutcome


@dataclass(frozen=True)
class CategoryBreakdown:
    category: str
    total: int
    passed: int

    @property
    def accuracy(self) -> float:
        return self.passed / self.total if self.total else 0.0


@dataclass(frozen=True)
class EvalReport:
    total: int
    passed: int
    accuracy: float
    retry_rate: float  # fraction of cases where the model needed >1 attempt
    error_rate: float  # fraction where every correction attempt failed
    zero_rows_rate: float  # fraction that returned 0 rows (correct or not)
    truncated_rate: float  # fraction whose result hit the row cap
    avg_attempts: float
    avg_latency_seconds: float
    max_latency_seconds: float
    by_category: dict[str, CategoryBreakdown]
    failures: list[EvalOutcome] = field(default_factory=list)

    def to_dict(self) -> dict:
        """JSON-serializable summary. Deliberately excludes the full,
        possibly-large `generated_sql`/`rows` detail for every case -
        that level of detail belongs in the CLI's separate `outcomes`
        list (see app.eval.cli and outcome_to_dict), not duplicated into
        every report."""
        return {
            "total": self.total,
            "passed": self.passed,
            "accuracy": round(self.accuracy, 4),
            "retry_rate": round(self.retry_rate, 4),
            "error_rate": round(self.error_rate, 4),
            "zero_rows_rate": round(self.zero_rows_rate, 4),
            "truncated_rate": round(self.truncated_rate, 4),
            "avg_attempts": round(self.avg_attempts, 4),
            "avg_latency_seconds": round(self.avg_latency_seconds, 4),
            "max_latency_seconds": round(self.max_latency_seconds, 4),
            "by_category": {
                category: {
                    "total": breakdown.total,
                    "passed": breakdown.passed,
                    "accuracy": round(breakdown.accuracy, 4),
                }
                for category, breakdown in self.by_category.items()
            },
            "failures": [outcome_to_dict(outcome) for outcome in self.failures],
        }


def outcome_to_dict(outcome: EvalOutcome) -> dict:
    """Full detail for one case - used both in EvalReport.to_dict()'s
    failures list and by the CLI for its complete per-case JSON output."""
    return {
        "case_id": outcome.case_id,
        "question": outcome.question,
        "category": outcome.category,
        "passed": outcome.passed,
        "generated_sql": outcome.generated_sql,
        "attempts": outcome.attempts,
        "truncated": outcome.truncated,
        "zero_rows": outcome.zero_rows,
        "error": outcome.error,
        "expected_row_count": outcome.expected_row_count,
        "actual_row_count": outcome.actual_row_count,
        "latency_seconds": round(outcome.latency_seconds, 4),
        "mismatch_reason": outcome.mismatch_reason,
    }


def summarize(outcomes: Sequence[EvalOutcome]) -> EvalReport:
    """Aggregates a completed eval run. Raises ValueError on an empty
    sequence rather than returning a report full of divide-by-zero
    placeholders - there is no meaningful accuracy for zero cases, and a
    caller that passes an empty list almost certainly has a bug (an empty
    --cases filter, say) worth surfacing immediately rather than silently
    reporting "0/0, 100% passed"."""
    if not outcomes:
        raise ValueError("Cannot summarize an empty list of eval outcomes.")

    total = len(outcomes)
    passed_outcomes = [o for o in outcomes if o.passed]
    failed_outcomes = [o for o in outcomes if not o.passed]

    category_totals: dict[str, int] = {}
    category_passed: dict[str, int] = {}
    for outcome in outcomes:
        category_totals[outcome.category] = category_totals.get(outcome.category, 0) + 1
        if outcome.passed:
            category_passed[outcome.category] = category_passed.get(outcome.category, 0) + 1
    by_category = {
        category: CategoryBreakdown(
            category=category, total=count, passed=category_passed.get(category, 0)
        )
        for category, count in sorted(category_totals.items())
    }

    latencies = [o.latency_seconds for o in outcomes]
    attempts = [o.attempts for o in outcomes]

    return EvalReport(
        total=total,
        passed=len(passed_outcomes),
        accuracy=len(passed_outcomes) / total,
        retry_rate=sum(o.attempts > 1 for o in outcomes) / total,
        error_rate=sum(o.error is not None for o in outcomes) / total,
        zero_rows_rate=sum(o.zero_rows for o in outcomes) / total,
        truncated_rate=sum(o.truncated for o in outcomes) / total,
        avg_attempts=sum(attempts) / total,
        avg_latency_seconds=sum(latencies) / total,
        max_latency_seconds=max(latencies),
        by_category=by_category,
        failures=failed_outcomes,
    )


def meets_threshold(report: EvalReport, min_accuracy: float) -> bool:
    """True if `report.accuracy` is at or above `min_accuracy`. This is
    the one check app.eval.cli uses to decide its process exit code, so a
    CI job can fail a build when eval accuracy regresses below an agreed
    bar - the whole point of "Step 7 is a CI-style regression check", not
    just a one-off report to read by hand."""
    return report.accuracy >= min_accuracy


def format_report(report: EvalReport) -> str:
    """Plain-text rendering for a terminal or a saved log file - no
    external formatting dependency, matching this project's zero-extra-
    dependency constraint."""
    lines = [
        "=== Eval Report ===",
        f"Total cases: {report.total}",
        f"Passed: {report.passed}/{report.total} ({report.accuracy:.1%})",
        "",
        f"Avg attempts: {report.avg_attempts:.2f}  "
        f"(retry rate: {report.retry_rate:.1%} of cases needed self-correction)",
        f"Error rate (exhausted all attempts): {report.error_rate:.1%}",
        f"Zero-row results: {report.zero_rows_rate:.1%}",
        f"Truncated results: {report.truncated_rate:.1%}",
        f"Latency: avg {report.avg_latency_seconds:.2f}s, max {report.max_latency_seconds:.2f}s",
        "",
        "By category:",
    ]
    for category, breakdown in sorted(report.by_category.items()):
        lines.append(
            f"  {category:<15} {breakdown.passed}/{breakdown.total}  ({breakdown.accuracy:.1%})"
        )

    if report.failures:
        lines.append("")
        lines.append("Failures:")
        for outcome in report.failures:
            lines.append(f"  [{outcome.case_id}] {outcome.question}")
            reason = outcome.mismatch_reason or outcome.error or "unknown reason"
            lines.append(f"    -> {reason}")

    return "\n".join(lines)
