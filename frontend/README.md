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
- Header with a live connection status pill (reflects the real `GET /schema` outcome), plus
  honest DEMO DATABASE and READ-ONLY badges.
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
