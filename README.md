# SQLPilot 🧭

**Ask your database a question in plain English. Get back real SQL, a real answer, and a transcript of exactly how the agent got there.**

SQLPilot is a self-correcting natural-language-to-SQL agent: it turns an English question into SQL, executes it against a live database, and — if the query fails or the model got something wrong — diagnoses the failure and retries automatically, up to a bounded number of attempts. Every stage is measured, every guardrail decision is logged, and nothing shown to the user is simulated or hardcoded.

<!-- It was built as a portfolio project to demonstrate agent design, testing discipline, and production-mindedness — not just "call an LLM and hope." If you're a recruiter skimming this, the short version is at the bottom.  -->
If you're a developer, welcome — this repo is built to be easy to run, easy to read, and easy to extend.

**[LIVE DEMO →](https://frontend-gamma-seven-88.vercel.app/)**
*(Backend is on Render's free tier and spins down after inactivity — the first request after a quiet period can take 30–50s to wake it up. This is a free-tier characteristic, not a bug; see Known Limitations.)*

---

## Why this exists

Most "ask your database a question" demos stop at "generate SQL and hope it runs." Real usage immediately breaks that:

- The model picks a column that doesn't exist, or writes SQL the dialect doesn't support.
- A query returns technically correct but misleading results (e.g. an aggregate over zero matching rows silently returns `NULL`, not an error).
- A well-meaning model occasionally writes something it shouldn't be allowed to run.
- A free-tier LLM provider has a bad five seconds.
- The same question costs nothing to ask once, but ten thousand times is a real bill.

SQLPilot is built around handling each of those honestly, as a visible part of the product rather than a hidden detail:

- **Self-correction, bounded.** A failed attempt (bad SQL, a timeout, a guardrail rejection) feeds its real error back to the model, which gets another shot — capped at a configurable maximum, never silently retried forever.
- **Guardrails that actually parse the SQL**, not pattern-match it.
- **Result validation that flags ambiguous-looking results** (like an all-`NULL` aggregate row) instead of presenting them as if they were a normal empty answer.
- **Transparent execution trace.** Every stage — schema introspection, table selection, sample-value sampling, each correction attempt — is timed with a real monotonic clock and shown to the user. If it isn't measured, it isn't shown.
- **Guardrails against cost, not just correctness.** Rate limiting and bounded provider retries exist because this demo is public and free-tier infrastructure isn't free past a point.

## How it works

```
"How many critical vulnerabilities are currently open?"
        │
        ▼
┌───────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│ Schema             │────▶│ Schema selection  │────▶│ SQL generation   │
│ introspection      │     │ (relevant tables  │     │ (Gemini, +real   │
│ (live, cached)     │     │  only, cached)     │     │  sample values)  │
└───────────────────┘     └──────────────────┘     └────────┬─────────┘
                                                              ▼
                                                    ┌─────────────────────┐
                                                    │ Safety guardrails   │
                                                    │ (sqlglot parse:     │
                                                    │  SELECT-only, known │
                                                    │  tables, row cap)   │
                                                    └────────┬────────────┘
                                                              ▼
                                                    ┌─────────────────────┐
                                                    │ Execute (read-only, │
                                                    │ timeout-bounded)    │
                                                    └────────┬────────────┘
                                             fails ─────────┘│ succeeds
                                              │               ▼
                                              │     ┌──────────────────────┐
                                              │     │ Result validation    │
                                              │     │ (zero_rows, all_null │
                                              │     │  flags — never       │
                                              │     │  blocking)           │
                                              │     └──────────┬───────────┘
                                              ▼                ▼
                                   retry (≤ max attempts)   return answer
                                   with the real error        + full trace
                                   fed back to the model
```

The agent never sees or assumes a fixed schema: every table, column, type, and foreign key relationship shown to the model and the UI comes from live introspection against whatever database is actually connected (`information_schema` via SQLAlchemy). Point it at a different `DATABASE_URL`, and it adapts — no code change, no hardcoded table name anywhere in the core agent.

## Features

**Agent core**
- Dynamic schema introspection (tables, columns, types, foreign keys), cached in-process with a TTL
- Schema selection — only the relevant tables for a given question are shown to the model, not the whole schema
- Sample-value hints for low-cardinality columns, so the model uses the data's real values (`'critical'`) instead of guessing a plausible-looking one (`'Critical'`)
- Self-correction loop: a failed attempt's real error is fed back to the model for a bounded number of retries
- Full execution trace returned with every response — every stage's real, measured duration, never simulated

**Safety**
- SQL safety guardrail built on a real parser (`sqlglot`), not a regex: exactly one statement, must be a `SELECT` (CTEs included), every referenced table must exist in the introspected schema
- Row-count cap enforced by rewriting the query's `LIMIT`, with an honest `truncated` flag — never silently dropping rows without saying so
- Query timeout
- Structured, one-line-per-request audit log (question, SQL, outcome, attempts, row count, whether a guardrail blocked it) — query *results* are never logged
- Rate limiting on every query (per-IP per minute, per-IP per day, and a global daily ceiling) so a public demo can't exhaust a free-tier LLM or database quota
- Bounded retry with backoff around transient LLM provider failures (503/504, timeouts) — separate from, and never confused with, the self-correction loop above

**Result validation**
- `zero_rows`: an honest, successful query that matched nothing
- `all_null`: a successful query that returned a row, but every value in it is SQL `NULL` — the case a plain `zero_rows` check can't see (`SUM`/`AVG`/`MIN`/`MAX` over zero matching rows returns one row with a `NULL` value, not zero rows)

**Frontend**
- React + TypeScript, built for clarity over cleverness: a schema explorer, a query box, a results table with CSV export, and an execution-trace panel that shows exactly what the backend above describes
- A live connection-health pill and a dynamic database-name badge — both sourced from a real health check against the connected database, never a hardcoded label
- Fully responsive, accessible, loading/empty/error states throughout

**Evaluation harness**
- A hand-checked dataset of question → reference-SQL pairs across count, filter, join, group-by, edge-case (e.g. filtering on a value absent from the data), and null-handling categories
- A CLI runner that scores the live agent against the dataset and reports pass rate and average attempts-to-success

## Tech stack

| Layer | Choice |
|---|---|
| Backend | FastAPI, Python 3.11+, SQLAlchemy |
| LLM | Google Gemini (`google-genai` SDK) |
| Database | PostgreSQL (Neon, free tier) in production; SQLite for local dev |
| SQL safety | `sqlglot` (real parsing, not regex) |
| Frontend | React, TypeScript, Vite |
| Hosting | Render (backend, free tier), Vercel (frontend) |
| Testing | pytest (backend), Vitest + Testing Library (frontend) |

Every piece was chosen to work on free tiers — this project has a genuine $0 running cost.

## Getting started

### Prerequisites
- Python 3.11+
- Node.js 18+
- A [Gemini API key](https://aistudio.google.com/) (free tier is enough)

### Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env   # then fill in GEMINI_API_KEY at minimum
uvicorn app.main:app --reload --port 8000
```

By default, this runs against a local SQLite file, auto-seeded with a synthetic "AppSec Testing & Vulnerability Tracker" dataset (8 tables: users, assets, test_cases, test_runs, defects, scans, vulnerabilities, scan_findings) — see `backend/app/db/seed_data.py`. Point `DATABASE_URL` at any Postgres/SQLite database instead and the agent introspects that one; no code changes needed.

Run the tests:
```bash
cd backend
pytest                 # 323 tests
ruff check .           # lint
mypy app                # types
```

Run the eval harness against your own key (makes real Gemini calls — budget your quota):
```bash
python -m app.eval.cli --json-out eval_report.json
```

### Frontend

```bash
cd frontend
npm install
cp .env.example .env.local   # VITE_API_URL=http://localhost:8000
npm run dev
```

```bash
npm test        # Vitest + Testing Library
npm run lint
npm run typecheck
npm run build
```

### Configuration

All backend configuration is environment-driven (`backend/.env.example` has every variable with a comment). A few worth knowing about:

| Variable | Default | What it does |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./sql_agent.db` | The only thing that differs between local dev and production |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | — / `gemini-2.5-flash` | LLM credentials and model |
| `MAX_CORRECTION_ATTEMPTS` | `3` | Self-correction retry cap |
| `MAX_ROWS` | `100` | Row cap enforced on every query |
| `QUERY_TIMEOUT_SECONDS` | `10` | Execution timeout |
| `RATE_LIMIT_PER_IP_PER_MINUTE` / `..._PER_DAY` / `RATE_LIMIT_GLOBAL_PER_DAY` | `10` / `50` / `300` | Public-demo cost protection |
| `RATE_LIMIT_TRUST_FORWARDED_FOR` | `false` | Only `true` behind a trusted proxy (e.g. Render) — see the comment in `app/config.py` before touching this |

## Project structure

```
backend/
  app/
    api/            FastAPI routes (query, schema, health) + typed error responses
    core/            the agent itself: introspection, selection, generation,
                      the correction loop, safety guardrails, rate limiting,
                      result validation, audit logging — schema-agnostic
    db/              SQLAlchemy models + seed data for the demo database only
                      (the agent never imports these — it introspects live)
    eval/            the eval dataset, runner, and CLI
  tests/             323 tests, mirroring the app/ structure
frontend/
  src/
    api/             typed fetch client, mirrors the backend's response models
    hooks/           useSchema, useQuery, useDatabaseHealth
    components/      Header, QueryInput, ResultsTable, ExecutionTrace, ...
  __tests__/
render.yaml           Render Blueprint for the backend
```

## Known limitations

Being upfront about these is part of the point of shipping this honestly, not a weakness to hide:

- **One database per deployment.** `DATABASE_URL` is read once at startup; there's no in-UI way for a visitor to connect their own database or supply credentials. The query/introspection logic itself is schema-agnostic and would work against any database once connected — multi-tenant "bring your own database" support (encrypted credential storage, per-session connections, a real read-only DB role per connection, and mitigating SSRF-style risk from connecting to arbitrary hosts) is a well-scoped but substantial feature, deliberately left as future work rather than half-built.
- **Free-tier cold starts.** Render's free web services spin down after inactivity; the first request after a quiet period can take 30–50 seconds. Neon's free tier has a similar (much shorter) cold-start.
- **Single-process rate limiting.** Rate-limit counters are kept in-process. If a deployment ever runs more than one backend process, each process would track its own counters independently, so the effective cap could be exceeded in that scenario. Not a concern on this project's current single-instance free-tier deployment, but worth knowing if you scale this up.
- **No multi-statement or write support, by design.** This is a read-only, single-`SELECT` agent. That's a safety boundary, not a gap to close.
- **Schema selection is simple.** It works well at this project's scale (a handful of tables). A schema with hundreds of tables would need a stronger selection strategy than "cap at N tables."
- **No row-level or table-level permission model.** Every table the connected database's own role can see is visible to every question asked against this deployment. Access control is expected to live at the database-role level (point `DATABASE_URL` at a role with only the access you intend to expose).

## Contributing

Issues and PRs are welcome. A few things that would genuinely help:
- A second LLM provider behind the same `LLMClient` interface (`app/core/llm_client.py`) — the retry/error-translation boundary is already designed for this
- A stronger schema-selection strategy for large schemas
- The multi-database / bring-your-own-connection feature described above

Please keep the two standing design rules in mind: the agent core must stay schema-agnostic (no hardcoded table/column names outside `app/db` and `app/eval`), and nothing shown to a user should ever be simulated, guessed, or hardcoded where a real measurement is possible.

Everything above is live at the demo link — not a mockup:)
<!-- ## For recruiters

This project demonstrates: -->
<!-- - **Agent design**: a bounded, observable self-correction loop — not an open-ended retry, and not a black box
- **Security-mindedness**: a real SQL parser for safety checks (not a regex), a found-and-fixed IP-spoofing vulnerability in the rate limiter (see git history), and rate limiting designed around actual cost exposure
- **Testing discipline**: 323 backend tests and 81 frontend tests, an eval harness that scores the agent's real-world accuracy, ruff/mypy/ESLint all clean
- **Production thinking**: structured audit logging, a fully measured execution trace, honest handling of ambiguous results, and a documented, deliberate list of what's out of scope rather than silently missing -->

