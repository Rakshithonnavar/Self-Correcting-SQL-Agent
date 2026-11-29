"""
Step 7 (Phase 2): a runnable entrypoint for the eval harness.

Usage (from backend/):
    python -m app.eval.cli
    python -m app.eval.cli --cases count_total_assets,fixed_vulnerability_count
    python -m app.eval.cli --min-accuracy 0.9 --json-out eval_report.json

Makes real calls to whichever LLM app.dependencies.get_llm_client() is
configured for (Gemini, reading GEMINI_API_KEY from backend/.env, same as
the running app) against whichever database settings.database_url points
at (DATABASE_URL from backend/.env - seed it first with
`python -m app.db.seed_data --reset` if it's empty). This burns real API
quota: each case is at least one call, more if the model needs
correcting (see app/eval/dataset.py's own docstring) - use --cases to run
a smaller, quota-friendly subset while iterating, rather than the full
set every time.

Exit codes, so this is usable as a CI gate and not just a script a human
reads the output of:
    0  ran, and accuracy met --min-accuracy
    1  ran, but accuracy fell below --min-accuracy (a real regression)
    2  did not run at all (bad arguments, missing API key) - distinct
       from 1 so a pipeline can tell "the eval failed" apart from
       "the eval couldn't even start".
"""

from __future__ import annotations

import argparse
import json
import sys

from app.config import get_settings
from app.db.connection import get_engine
from app.dependencies import get_llm_client
from app.eval.dataset import get_cases
from app.eval.report import format_report, meets_threshold, outcome_to_dict, summarize
from app.eval.runner import run_eval


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the SQL agent's eval suite.")
    parser.add_argument(
        "--cases",
        default=None,
        help="Comma-separated eval case ids to run (default: all cases in the dataset).",
    )
    parser.add_argument(
        "--min-accuracy",
        type=float,
        default=0.8,
        help="Exit with status 1 if accuracy falls below this fraction (default: 0.8).",
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="Optional file path to write the full report and per-case results as JSON.",
    )
    args = parser.parse_args(argv)

    case_ids = [case_id.strip() for case_id in args.cases.split(",")] if args.cases else None
    try:
        cases = get_cases(case_ids)
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    settings = get_settings()
    if not settings.gemini_api_key:
        print(
            "error: GEMINI_API_KEY is not set (check backend/.env) - the eval harness "
            "makes real calls to the configured LLM and needs a working key to run.",
            file=sys.stderr,
        )
        return 2

    engine = get_engine()
    llm = get_llm_client()

    print(f"Running {len(cases)} eval case(s) against {settings.database_url} ...")
    outcomes = run_eval(cases, engine, llm, settings)
    report = summarize(outcomes)

    print()
    print(format_report(report))

    if args.json_out:
        payload = {
            "report": report.to_dict(),
            "outcomes": [outcome_to_dict(outcome) for outcome in outcomes],
        }
        with open(args.json_out, "w", encoding="utf-8") as json_file:
            json.dump(payload, json_file, indent=2)
        print(f"\nFull report written to {args.json_out}")

    passed_threshold = meets_threshold(report, args.min_accuracy)
    if not passed_threshold:
        print(
            f"\nFAIL: accuracy {report.accuracy:.1%} is below the required "
            f"{args.min_accuracy:.1%} threshold.",
            file=sys.stderr,
        )
    return 0 if passed_threshold else 1


if __name__ == "__main__":
    sys.exit(main())
