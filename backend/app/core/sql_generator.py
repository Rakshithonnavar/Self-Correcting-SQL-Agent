"""
Question + schema -> SQL, via an LLMClient.

Step 2 gave this a naive, no-retry generate_sql(): it turns natural
language into a SQL string and never executes or retries anything itself.

Step 4 adds generate_corrected_sql(): the same job, but also told what SQL
was tried before and exactly why it failed (a database error, or this
agent's own SELECT-only guard), so the model can fix the specific problem
instead of guessing again from scratch. The self-correction loop that
calls it lives in app/core/correction_loop.py, not here — this module
stays limited to "turn a prompt into a SQL string", regardless of which
prompt.

Step 7's eval run surfaced a real failure worth a permanent fix: asked
for a value that doesn't exist in the data ("the QA environment", when
only dev/staging/production exist), the model silently substituted a
different, real value it had seen in the schema's sample data instead of
using the literal value the user named — turning an honest zero-row
answer into a wrong one. Both prompts below now say explicitly to use a
named literal value exactly as given, never to substitute a different
real one, so an unmatched filter returns zero rows truthfully rather
than quietly answering a different question. This is deliberately one
general rule, not a special case for "QA"/environment specifically —
app.eval.dataset.py's test_cases/unknown_* cases check it generalizes to
an unrelated column (vulnerability status) too, since a rule narrow
enough to only fix the one eval case that exposed it would be fitted to
the eval set rather than the actual problem.

Step 8 adds a `dialect` parameter to both prompts: the model is told which
SQL dialect to target (SQLite locally, PostgreSQL/Neon in production), so
it never has a reason to write a dialect-specific construct (SQLite's
`DATE('now', '-7 days')`, say) against a database that doesn't support it.
This is a proactive fix on top of the already-working reactive one — a
dialect mismatch that still slips through fails to parse or execute
against the target engine, which self-correction already retries via
UnsafeSQLError/QueryExecutionError — so getting this wrong is a quality
issue, not a safety one. The dialect string passed in should be the same
one app.core.sql_safety.dialect_for_engine() computed for the connected
engine, so the model is told the truth about what it's writing for.

Both prompts instruct the model to respond with ONLY a SQL statement, no
markdown fencing or commentary, but models don't always comply, so
extract_sql() strips common wrapping (```sql fences, a trailing semicolon)
defensively.
"""

from __future__ import annotations

import re

from app.core.errors import SQLGenerationError
from app.core.llm_client import LLMClient
from app.core.schema_introspector import SchemaSnapshot

SQL_GENERATION_PROMPT = """You are a SQL assistant. Given a database schema and a question \
in English, write a single SQL query that answers the question.

Rules:
- Use ONLY the tables and columns shown in the schema below. Never invent a table or column name.
- Write exactly one SQL statement. Do not include explanations, comments, or markdown formatting.
- Only SELECT statements are allowed. Never write INSERT, UPDATE, DELETE, DROP, or ALTER.
- Write {dialect} SQL. Use only syntax, functions, and date/string handling that {dialect} \
supports — never another dialect's equivalents.
- When the question names a specific literal value to filter on (a status, category, name, \
environment, etc.), use that exact value in the query, even if it does not appear among any \
sample values shown in the schema below. Never substitute a different, real value instead — \
if the named value genuinely is not in the data, the correct answer is a query that returns \
zero rows, not a query that silently answers a different question.

SCHEMA:
{schema}

QUESTION:
{question}

SQL:"""

CORRECTION_PROMPT = """You are a SQL assistant. A SQL query you previously wrote for the question \
below did not work. Write a corrected SQL query that fixes the problem and answers the question.

Rules:
- Use ONLY the tables and columns shown in the schema below. Never invent a table or column name.
- Write exactly one SQL statement. Do not include explanations, comments, or markdown formatting.
- Only SELECT statements are allowed. Never write INSERT, UPDATE, DELETE, DROP, or ALTER.
- Write {dialect} SQL. Use only syntax, functions, and date/string handling that {dialect} \
supports — never another dialect's equivalents.
- When the question names a specific literal value to filter on (a status, category, name, \
environment, etc.), use that exact value in the query, even if it does not appear among any \
sample values shown in the schema below. Never substitute a different, real value instead — \
if the named value genuinely is not in the data, the correct answer is a query that returns \
zero rows, not a query that silently answers a different question. This applies here too: fix \
only the specific problem described below, and do not change which literal value the query \
filters on unless the error itself is about that value.

SCHEMA:
{schema}

QUESTION:
{question}

PREVIOUS SQL (this failed):
{failed_sql}

ERROR:
{error_message}

Write a corrected SQL query. Do not repeat the same mistake.

SQL:"""

_CODE_FENCE_RE = re.compile(r"^```(?:sql)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)
# Matches stray markup such as "</comment>" that models sometimes emit.
_TAG_RE = re.compile(r"</?[A-Za-z][^>\n]*>")

# sqlglot dialect names (what dialect_for_engine() returns) -> a human-
# readable name for the prompt text. Falls back to the raw dialect string
# itself for anything not listed here, so an unmapped dialect still
# produces a sensible (if less polished) prompt instead of failing.
_DIALECT_DISPLAY_NAMES = {
    "sqlite": "SQLite",
    "postgres": "PostgreSQL",
}


def _display_dialect(dialect: str) -> str:
    """Human-readable dialect name for prompt text."""
    return _DIALECT_DISPLAY_NAMES.get(dialect, dialect)


def build_prompt(
    question: str,
    schema: SchemaSnapshot,
    only_tables: list[str] | None = None,
    dialect: str = "sqlite",
) -> str:
    """Render the prompt sent to the LLM. Exposed separately so Step 4's
    self-correction loop can reuse it when building a retry prompt.

    `dialect` is a sqlglot dialect name (e.g. "sqlite", "postgres") — the
    same value app.core.sql_safety.dialect_for_engine() returns for the
    connected engine. Defaults to "sqlite" to match this project's local
    default database, not because sqlite is in any way privileged."""
    schema_text = schema.to_prompt_text(only_tables=only_tables)
    return SQL_GENERATION_PROMPT.format(
        schema=schema_text, question=question, dialect=_display_dialect(dialect)
    )


def extract_sql(raw_response: str) -> str:
    """
    Turn a raw model reply into one SQL statement. Defensive because models
    don't always follow instructions:
      - strips markdown code fences
      - strips stray markup tags (e.g. "</comment>")
      - keeps only the first statement (anything after ";" is dropped, so a
        stacked "DROP TABLE" never reaches the database)
      - drops a repeated copy of the same statement on later lines
    Safety note: this is cleanup, not a security control. app.core.sql_safety
    is what actually blocks write statements, on every execution attempt.
    """
    cleaned = _CODE_FENCE_RE.sub("", raw_response)
    cleaned = _TAG_RE.sub("", cleaned).strip()
    cleaned = cleaned.split(";")[0].strip()

    kept: list[str] = []
    for line in cleaned.splitlines():
        if kept and line.strip().upper().startswith(("SELECT", "WITH")):
            break
        kept.append(line)
    return "\n".join(kept).strip()


def build_correction_prompt(
    question: str,
    schema: SchemaSnapshot,
    failed_sql: str,
    error_message: str,
    only_tables: list[str] | None = None,
    dialect: str = "sqlite",
) -> str:
    """Render the retry prompt used by Step 4's self-correction loop,
    carrying forward the same table selection as the original attempt so
    the model sees a consistent view of the schema across retries. See
    build_prompt() for what `dialect` expects."""
    schema_text = schema.to_prompt_text(only_tables=only_tables)
    return CORRECTION_PROMPT.format(
        schema=schema_text,
        question=question,
        failed_sql=failed_sql,
        error_message=error_message,
        dialect=_display_dialect(dialect),
    )


def generate_sql(
    question: str,
    schema: SchemaSnapshot,
    llm: LLMClient,
    only_tables: list[str] | None = None,
    dialect: str = "sqlite",
) -> str:
    """
    Question + schema -> SQL string. No execution, no retry — that is
    app.core.correction_loop's job. Raises SQLGenerationError if the model
    returns nothing usable. See build_prompt() for what `dialect` expects.
    """
    prompt = build_prompt(question, schema, only_tables=only_tables, dialect=dialect)
    raw_response = llm.generate(prompt)
    sql = extract_sql(raw_response)
    if not sql:
        raise SQLGenerationError(f"LLM returned an empty SQL query for question: {question!r}")
    return sql


def generate_corrected_sql(
    question: str,
    schema: SchemaSnapshot,
    llm: LLMClient,
    failed_sql: str,
    error_message: str,
    only_tables: list[str] | None = None,
    dialect: str = "sqlite",
) -> str:
    """
    Like generate_sql(), but prompts with the previous attempt and its
    exact error so the model corrects the specific problem instead of
    generating blind. Raises SQLGenerationError if the model returns
    nothing usable — exactly like generate_sql(), so callers (the
    correction loop) can treat both the same way. See build_prompt() for
    what `dialect` expects.
    """
    prompt = build_correction_prompt(
        question,
        schema,
        failed_sql,
        error_message,
        only_tables=only_tables,
        dialect=dialect,
    )
    raw_response = llm.generate(prompt)
    sql = extract_sql(raw_response)
    if not sql:
        raise SQLGenerationError(
            f"LLM returned an empty corrected SQL query for question: {question!r}"
        )
    return sql
