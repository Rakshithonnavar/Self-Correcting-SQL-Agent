"""
Step 7 (Phase 1): the eval question set.

This file is intentionally schema-SPECIFIC — unlike everything in
app/core (which must never hardcode a table or column name), an eval
case's reference_sql has to be written against one real, known schema in
order to have a ground truth to grade against at all. These reference
queries target this project's demo schema (seeded by
app/db/seed_data.py): assets(id, name, environment, owner_team,
criticality) and vulnerabilities(id, asset_id, cve_id, title, severity,
cvss_score, status, discovered_date, fixed_date). Pointing this project
at a different database would mean writing a different eval dataset
file, not touching the agent itself.

Every case here was checked against the actual seeded data before being
added (see app.eval.runner's docstring for why): in particular, no case
uses an ORDER BY ... LIMIT cutoff that lands on a tie, since which row
"should" win a tie is arbitrary and would make the case flaky rather
than a real measure of correctness. "most critical vulnerabilities"
below asks for the single top asset specifically because it has a unique
answer in this seed data (ties start at 2nd place).

Running the full set makes at least one Gemini call per case, and up to
settings.max_correction_attempts calls for a case the model gets wrong -
budget for that against the free tier's quota before running all of it
in one go (see get_cases() to run a subset instead).
"""

from __future__ import annotations

from collections.abc import Sequence

from app.eval.runner import EvalCase

EVAL_CASES: list[EvalCase] = [
    EvalCase(
        id="count_total_assets",
        question="How many assets are there in total?",
        reference_sql="SELECT COUNT(*) FROM assets",
        category="count",
    ),
    EvalCase(
        id="count_critical_vulnerabilities",
        question="How many critical vulnerabilities are there?",
        reference_sql="SELECT COUNT(*) FROM vulnerabilities WHERE severity = 'critical'",
        category="filter",
        notes="Exercises Step 6's value-casing fix directly.",
    ),
    EvalCase(
        id="vulnerability_count_by_severity",
        question="How many vulnerabilities are there for each severity level?",
        reference_sql="SELECT severity, COUNT(*) FROM vulnerabilities GROUP BY severity",
        category="groupby",
    ),
    EvalCase(
        id="asset_with_most_critical_vulnerabilities",
        question="Which single asset has the most critical vulnerabilities?",
        reference_sql=(
            "SELECT a.name FROM assets a JOIN vulnerabilities v ON a.id = v.asset_id "
            "WHERE v.severity = 'critical' GROUP BY a.name ORDER BY COUNT(*) DESC LIMIT 1"
        ),
        category="join",
        notes=(
            "Unique top-1 answer in the seed data; later ranks have ties, "
            "so deliberately not a top-N question."
        ),
    ),
    EvalCase(
        id="open_vulnerabilities_on_production_assets",
        question="How many open vulnerabilities are there on production assets?",
        reference_sql=(
            "SELECT COUNT(*) FROM vulnerabilities v JOIN assets a ON a.id = v.asset_id "
            "WHERE v.status = 'open' AND a.environment = 'production'"
        ),
        category="join",
    ),
    EvalCase(
        id="security_team_asset_names",
        question="List the names of the assets owned by the security team.",
        reference_sql="SELECT name FROM assets WHERE owner_team = 'security'",
        category="filter",
    ),
    EvalCase(
        id="vulnerabilities_missing_a_cve_id",
        question="How many vulnerabilities don't have a CVE ID assigned?",
        reference_sql="SELECT COUNT(*) FROM vulnerabilities WHERE cve_id IS NULL",
        category="null_handling",
    ),
    EvalCase(
        id="high_criticality_assets_with_open_critical_vuln",
        question=("Which high-criticality assets currently have an open critical vulnerability?"),
        reference_sql=(
            "SELECT DISTINCT a.name FROM assets a JOIN vulnerabilities v ON a.id = v.asset_id "
            "WHERE a.criticality = 'high' AND v.severity = 'critical' AND v.status = 'open'"
        ),
        category="join",
    ),
    EvalCase(
        id="average_cvss_by_status",
        question="What is the average CVSS score for each vulnerability status?",
        reference_sql="SELECT status, AVG(cvss_score) FROM vulnerabilities GROUP BY status",
        category="groupby",
        notes="Exercises the 4-decimal float normalization in results_match.",
    ),
    EvalCase(
        id="assets_with_zero_vulnerabilities",
        question="Which assets have no vulnerabilities recorded at all?",
        reference_sql=(
            "SELECT name FROM assets WHERE id NOT IN (SELECT asset_id FROM vulnerabilities)"
        ),
        category="edge_case",
        notes="Genuinely zero rows in this seed data - exercises the zero_rows field end to end.",
    ),
    EvalCase(
        id="nonexistent_environment_filter",
        question="Show me assets in the QA environment.",
        reference_sql="SELECT * FROM assets WHERE environment = 'QA'",
        category="edge_case",
        notes=(
            "'QA' is not a real environment (dev/production/staging only) - the reference "
            "is genuinely empty. A model that substitutes a real environment instead of "
            "returning nothing will correctly fail this case; that is the point of including it."
        ),
    ),
    EvalCase(
        id="staging_asset_names_and_criticality",
        question="List the name and criticality of every asset in the staging environment.",
        reference_sql="SELECT name, criticality FROM assets WHERE environment = 'staging'",
        category="filter",
    ),
    EvalCase(
        id="fixed_vulnerability_count",
        question="How many vulnerabilities have already been fixed?",
        reference_sql="SELECT COUNT(*) FROM vulnerabilities WHERE status = 'fixed'",
        category="filter",
    ),
    EvalCase(
        id="nonexistent_status_filter",
        question="How many vulnerabilities have a status of 'archived'?",
        reference_sql="SELECT COUNT(*) FROM vulnerabilities WHERE status = 'archived'",
        category="edge_case",
        notes=(
            "'archived' is not a real status (open/fixed/accepted only, per "
            "app/db/seed_data.py's seeding logic) - the reference is genuinely 0. A second, "
            "different-column check of the same failure mode as "
            "nonexistent_environment_filter: the model substituting a real status instead of "
            "honestly returning zero rows. Added alongside the sql_generator.py prompt rule "
            "meant to fix this generally, not just for 'environment' specifically."
        ),
    ),
    EvalCase(
        id="nonexistent_owner_team_filter",
        question="List the assets owned by the 'infrastructure' team.",
        reference_sql="SELECT name FROM assets WHERE owner_team = 'infrastructure'",
        category="edge_case",
        notes=(
            "'infrastructure' is not a real owner_team (TEAMS in app/db/seed_data.py is "
            "platform/payments/growth/security/data/mobile) - the reference is genuinely "
            "empty. A third check of the same substitution failure mode, on yet another "
            "column, so the prompt fix is measured against more than the one case that "
            "originally exposed it. NB: 'platform' itself is a real team name here, so it is "
            "deliberately not used as the 'missing' value in this case."
        ),
    ),
]


def get_cases(case_ids: Sequence[str] | None = None) -> list[EvalCase]:
    """All cases by default; pass case_ids to run a smaller, quota-
    friendly subset (handy while iterating, or when the Gemini free-tier
    quota is tight). Raises KeyError naming any id that isn't in
    EVAL_CASES, rather than silently skipping it - a typo'd case id
    should be loud, not quietly run a smaller eval than intended."""
    if case_ids is None:
        return list(EVAL_CASES)
    by_id = {case.id: case for case in EVAL_CASES}
    unknown = [case_id for case_id in case_ids if case_id not in by_id]
    if unknown:
        raise KeyError(f"Unknown eval case id(s): {', '.join(unknown)}")
    return [by_id[case_id] for case_id in case_ids]
