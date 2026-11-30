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

**Deliberately not yet implemented** (Phase 2, per the agreed plan): the agent execution trace
and the measured per-attempt/per-stage timing it depends on. The backend doesn't instrument those
stages yet, and this project's own design principle is to never display trace or status data that
wasn't actually measured — so that panel waits until there's something real to show.
