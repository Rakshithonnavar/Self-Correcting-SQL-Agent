/**
 * Mirrors the backend's Pydantic response models exactly
 * (backend/app/api/routes_query.py's QueryResponse,
 * backend/app/api/routes_schema.py's SchemaResponse). Kept hand-written
 * rather than generated so a backend field rename shows up here as a
 * type error at the one place each field is actually read, instead of
 * silently passing through an `any`.
 */

export interface QueryRequest {
  question: string;
}

/** One pre-loop pipeline stage's real, measured cost (Step 9 Phase 2).
 * `name` is a plain literal label for what actually ran — never a
 * reframed/invented name — matching backend/app/api/routes_query.py's
 * StageTrace exactly: "schema_introspection" | "table_selection" |
 * "sample_value_population". A stage the backend didn't run (sample-value
 * population, when disabled) is simply absent from the array; there is no
 * disabled/zero placeholder entry for it.
 *
 * `cached` (performance tuning, same phase) is true only when THIS stage,
 * THIS request, was served from the backend's in-process schema cache
 * instead of reading the database — never guessed or defaulted true on
 * the frontend; `table_selection` is never cached, so it is always false
 * there. The duration shown is still the real measured time either way
 * (a cache hit is fast but not literally zero), so a cached stage still
 * has an honest, non-fabricated number next to it. */
export interface StageTrace {
  name: string;
  duration_ms: number;
  cached: boolean;
}

/** One correction-loop attempt, mirroring the backend's AttemptTrace
 * exactly. `stage` is "success" or whichever real guardrail/execution
 * stage this attempt failed at: "validation" | "execution" | "timeout". */
export interface AttemptTrace {
  attempt_number: number;
  stage: string;
  duration_ms: number;
  error: string | null;
}

/** The full, real record of one request's pipeline run — every field here
 * was actually measured by the backend with a monotonic clock. This
 * project's own design principle is to never display trace or status data
 * that wasn't actually measured, so nothing in the frontend may invent,
 * interpolate, or animate a value this type doesn't carry. */
export interface ExecutionTrace {
  stages: StageTrace[];
  attempts: AttemptTrace[];
  total_duration_ms: number;
}

export interface QueryResponse {
  question: string;
  sql: string;
  columns: string[];
  rows: Array<Record<string, unknown>>;
  row_count: number;
  error: string | null;
  attempts: number;
  truncated: boolean;
  zero_rows: boolean;
  trace: ExecutionTrace;
}

export interface ColumnSchema {
  name: string;
  type: string;
  nullable: boolean;
  primary_key: boolean;
}

export interface ForeignKeySchema {
  column: string;
  references_table: string;
  references_column: string;
}

export interface TableSchema {
  name: string;
  columns: ColumnSchema[];
  foreign_keys: ForeignKeySchema[];
  primary_key_columns: string[];
}

export interface SchemaResponse {
  dialect: string;
  tables: TableSchema[];
}

/** Mirrors backend/app/api/routes_health.py's DatabaseHealthResponse
 * exactly. `connected` and `latency_ms` come from a real "SELECT 1" round
 * trip the backend makes on this request — never inferred from a previous
 * request, a cache, or a fast response time (see that route's module
 * docstring for the full honesty rationale this project holds every
 * status field to). `database` is the real database name read off the
 * backend's own connection — never a raw connection string, so it can
 * never carry a credential. */
export interface DatabaseHealth {
  connected: boolean;
  database: string | null;
  dialect: string;
  latency_ms: number;
  error: string | null;
}

/**
 * Every non-2xx response from the backend has this exact shape
 * (backend/app/api/errors.py): {"detail": {"code", "message", ...}}.
 * FastAPI's own built-in validation errors (422, before this app's code
 * ever runs) instead send {"detail": [...]} — an array, not an object —
 * so `detail` is typed loosely and parsed defensively in client.ts rather
 * than trusted blindly.
 */
export interface ApiErrorBody {
  detail?:
    | { code?: string; message?: string; retry_after_seconds?: number }
    | unknown[]
    | string;
}
