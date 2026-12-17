# SQLPilot frontend

React + TypeScript + Vite frontend for the Self-Correcting SQL Agent (Step 9, Phase 1).

## Setup

```bash
cd frontend
npm install
cp .env.example .env.local   # edit if your backend runs somewhere other than localhost:8000
```

## Run locally

Start the backend first (from `backend/`, with its own `.env` configured):

```bash
uvicorn app.main:app --reload
```

Then, from `frontend/`:

```bash
npm run dev
```

Open the URL Vite prints (defaults to `http://localhost:5173`). The backend's
`CORS_ORIGINS` setting must include that origin — it already does by default
for local development (see `backend/app/config.py`).

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Start the Vite dev server with hot reload |
| `npm run build` | Type-check, then build a production bundle to `dist/` |
| `npm run preview` | Serve the production build locally |
| `npm test` | Run the Vitest suite once |
| `npm run test:watch` | Run tests in watch mode |
| `npm run lint` | Run ESLint |
| `npm run typecheck` | Type-check without emitting output |

## What's implemented (Phase 1)

- Query input (Enter to ask, Shift+Enter for a new line), wired to `POST /query`.
- Generated SQL display with lightweight syntax highlighting, line numbers, and copy-to-clipboard.
- Results table: sortable columns, CSV export, sticky header, truncated/zero-rows indicators.
- Schema explorer: real tables/columns/types/foreign keys from `GET /schema` — expandable, filterable.
- Suggested questions, grouped by category.
- Header with a live connection status pill (reflects the real `GET /schema` outcome), plus a
  dynamic database-name badge (the real connected database's name, from `GET /health/db`) and a
  READ-ONLY badge.
- Full responsive layout (desktop/tablet/mobile), loading/empty/error states, accessible labels
  and focus states throughout.

## What's implemented (Phase 2)

- **Execution trace panel**: a real, measured record of exactly what the backend did for this
  request — schema introspection, table selection, and (when enabled) sample-value population as
  timed pre-loop stages, plus every self-correction attempt labeled with the real guardrail/
  execution outcome that produced it (`validation`, `execution`, `timeout`, or `success`) and its
  own real duration. Every number comes from `backend/app/core/correction_loop.py` and
  `backend/app/api/routes_query.py` timing the actual work with `time.monotonic()` — nothing here
  is estimated, interpolated, or animated to *look* like progress. This directly follows the
  project's own design principle: never display trace or status data that wasn't actually
  measured.
- `QueryResponse.trace` (new field) carries this data to the frontend; `ExecutionTrace.tsx` renders
  it, reframed as real pipeline stages rather than a generic "tool call" timeline, since this
  project's pipeline is a fixed sequence of deterministic steps, not an open-ended tool-using agent.

## Performance tuning (Phase 2 follow-up)

Against a networked database, re-reading the full schema structure and re-sampling every column on
every single `/query` request was costing several real seconds per request — SQLAlchemy's inspector
issues several round trips per table, and sampling issues one more per low-cardinality text column.
Neither depends on the question being asked, so both are now cached in-process with a TTL (default
5 minutes, `backend/app/core/schema_cache.py`), shared between `/query` and `GET /schema`. The
execution trace's `cached` flag on a stage reflects this honestly: `true` only when that stage,
*this* request, was actually served from cache rather than a live database read — never guessed from
a fast duration, since a live read can legitimately be fast too. Pass `GET /schema?refresh=true` to
force a live re-read after a migration, without waiting out the TTL.

## What's implemented (Phase 3)

- **Mobile/tablet drawer** for the schema explorer and suggested questions. Below 860px (matching
  `App.module.css`'s existing breakpoint, named once as `SIDEBAR_DRAWER_BREAKPOINT` in `App.tsx` so
  the two can't silently drift apart), the sidebar is replaced by a single toggle button and a
  `Drawer` component — not rendered twice and hidden with CSS, which would have duplicated
  interactive elements and their ids. `useMediaQuery` (new hook, a thin `window.matchMedia`
  subscription) decides which one mounts. The execution trace panel deliberately stays inline in
  the main column at every width, rather than also moving into a drawer: unlike the schema
  explorer (reference material, read occasionally), the trace is the direct result of the question
  the user just asked — burying it behind a tap would work against the page's own flow, not help it.
- **Drawer accessibility**: `role="dialog"` + `aria-modal`, Escape and a backdrop click both close
  it, Tab/Shift+Tab are trapped to the panel's own focusable elements while open, and focus returns
  to whatever opened it on close — all covered by `src/__tests__/Drawer.test.tsx`.
- **Accessibility pass** across the existing components:
  - `ResultsTable`'s sortable column headers now report `aria-sort` (`none`/`ascending`/`descending`),
    not just a visual arrow icon.
  - `SchemaExplorer`'s primary-key/foreign-key badges are keyboard-focusable and carry a real
    `aria-label` (e.g. "Foreign key, references users.id"), not only a mouse-hover `title`.
  - `SqlPanel`'s copy button's accessible name changes with its state ("Copy SQL to clipboard" →
    "Copied to clipboard"), backed by a visually-hidden `aria-live="polite"` region, since a
    `title`/`aria-label` change alone isn't reliably announced by every screen reader.
  - A standard "skip to main content" link, visible only on keyboard focus, lets a keyboard user
    jump straight past the header instead of tabbing through it on every page load.
  - `App.tsx`'s "New question" reset returns focus to the query textarea, rather than leaving it on
    the button that was just removed from the page.
- No new runtime dependencies were added for any of this — the drawer, the media-query hook, and
  every accessibility fix are plain React/CSS, keeping the bundle size (and therefore load
  performance) essentially unchanged from Phase 2.

**Out of scope, by design**: dark mode (never asked for; would need a second pass over every color
token in `styles/tokens.css`, not a quick addition).

## What's implemented (Step 10): live database health check

The header's connection pill used to reflect only the one-time outcome of the initial `GET
/schema` fetch on page load — accurate at that moment, but frozen afterward even if the database
dropped later. `GET /health/db` (new backend route, `backend/app/api/routes_health.py`) runs a
real `SELECT 1` against the live database on every call and reports whether it succeeded, plus the
real round-trip latency — both measured with `time.monotonic()`, matching this project's existing
rule against showing fabricated status. The database name in the response comes from the engine's
own URL object (`engine.url.database`), never the raw connection string, so a credential can never
reach this endpoint; verified directly against both SQLite and Postgres connection URLs, not
assumed.

`useDatabaseHealth` (new hook, `src/hooks/useDatabaseHealth.ts`) polls this endpoint every 15
seconds with a self-scheduling `setTimeout` chain (never two requests in flight at once) and feeds
the result into `App.tsx`: the initial "connecting"/"connected" read still comes from the one-shot
schema fetch, but once that succeeds, the live poll takes over, so the pill now reflects the
database's *current* reachability, not just its state at page load. When connected, the pill also
shows the real measured latency (e.g. "Connected · PostgreSQL · 42 ms") — omitted entirely, not
shown as 0 or "—", whenever a value hasn't actually been measured yet.

This new endpoint is deliberately **not** wired up as Render's own platform-level health check
(that stays on the existing dependency-free `GET /health`) — see `routes_health.py`'s docstring for
why a single slow database round trip shouldn't cause a hosting platform to restart an otherwise
healthy process.

**Known pre-existing issue, found while testing this feature, not fixed here**: `Header.tsx`'s
dialect label only maps the exact string `"postgres"` to the display text "PostgreSQL". The real
backend reports `engine.dialect.name`, which for a Postgres/Neon connection is `"postgresql"` (not
`"postgres"` — that's sqlglot's dialect name, used elsewhere in this codebase for SQL parsing, not
SQLAlchemy's). In production this means the header has likely always shown the raw string
"postgresql" rather than "PostgreSQL". Left as a separate, explicit follow-up rather than folded
silently into this change.

### RCA follow-up: a transient failure could leave the pill wrong for seconds

**Symptom observed in production**: the header pill briefly showed "Connection failed" at the same
moment a query asked by the user succeeded.

**Root cause, confirmed by reading the code rather than guessed**: not a stale pooled connection —
`get_engine()` (`backend/app/db/connection.py`) already sets `pool_pre_ping=True` for Postgres
specifically to guard against Neon's serverless auto-suspend silently closing a pooled connection,
and both `/health/db` and `/query` share that one engine, so a dead pooled connection would be
caught and transparently replaced for both paths identically. The actual gap: `check_database_health`
made exactly one connection attempt, with no retry, while the poll fires automatically every 15
seconds regardless of what the user is doing. A transient failure *establishing a brand-new
connection* (something pre-ping — which only re-validates connections already sitting in the pool —
can't help with) during a Render/Neon free-tier resume-from-idle could cause one automatic poll to
report disconnected; the next real recovery check wasn't due for up to 15 more seconds. A query
clicked a few seconds later, by human reaction time, landed after the transient had already passed
and succeeded on its own first attempt — while the stale pill from the earlier failed poll was still
showing.

**Fix, two parts, so the stale window shrinks in both directions**:
- `check_database_health` (`backend/app/core/health.py`) now retries once, after a short 0.3s pause,
  before concluding the database is unreachable — absorbing the single-attempt transient failures
  described above before they ever reach the frontend. `latency_ms` reflects the full attempt
  sequence (including the retry and its delay), never just the final try, so a retried-into-success
  check is never mistaken for one that was fast from the start.
- `useDatabaseHealth` (`src/hooks/useDatabaseHealth.ts`) re-checks 3 seconds after any error, instead
  of waiting out the full 15-second interval, falling back to the normal cadence again as soon as a
  check succeeds — bounding the worst-case staleness window to a few seconds instead of up to 15.
