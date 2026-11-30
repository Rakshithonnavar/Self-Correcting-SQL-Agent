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
