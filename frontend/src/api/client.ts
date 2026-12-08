import type { ApiErrorBody, DatabaseHealth, QueryRequest, QueryResponse, SchemaResponse } from "./types";

/**
 * The backend's base URL. Vite only ever inlines variables prefixed
 * VITE_ into the client bundle (see .env.example) — nothing else from
 * the environment reaches the browser, so there's no risk of an
 * unrelated secret leaking into this build. Defaults to the backend's
 * own local-dev port (backend/app/main.py's docstring) so `npm run dev`
 * works out of the box against a locally running backend with no setup.
 */
const API_BASE_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

/** Thrown for any non-2xx response. Carries the backend's own machine-
 * readable `code` when available, so callers can branch on it (e.g. a
 * 429 llm_quota_exceeded) without re-parsing the response body. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  readonly retryAfterSeconds: number | undefined;

  constructor(message: string, status: number, code?: string, retryAfterSeconds?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

/**
 * Turns a non-2xx response body into a readable message, without ever
 * trusting its shape — this is the one place client code has to assume
 * the server is well-behaved, so it degrades gracefully for anything
 * unexpected (a proxy's HTML error page, FastAPI's own 422 validation
 * array, a network device's captive-portal response) instead of
 * crashing on `body.detail.message` being undefined.
 */
interface ParsedError {
  message: string;
  code?: string;
  retryAfterSeconds?: number;
}

function parseErrorBody(body: unknown, fallback: string): ParsedError {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as ApiErrorBody).detail;
    if (detail && typeof detail === "object" && !Array.isArray(detail)) {
      const { code, message, retry_after_seconds } = detail as {
        code?: string;
        message?: string;
        retry_after_seconds?: number;
      };
      if (typeof message === "string" && message.length > 0) {
        return { message, code, retryAfterSeconds: retry_after_seconds };
      }
    }
    if (typeof detail === "string" && detail.length > 0) {
      return { message: detail };
    }
  }
  return { message: fallback };
}

async function parseJsonSafely(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    // Not every error response is JSON (a proxy timeout page, an empty
    // 502 body) — treat that as "no structured body" rather than failing
    // the whole request on a parse error on top of the original one.
    return undefined;
  }
}

async function request<TResponse>(
  path: string,
  init: RequestInit,
  signal: AbortSignal | undefined,
): Promise<TResponse> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, signal });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") {
      throw cause; // let callers distinguish a deliberate cancellation
    }
    throw new ApiError(
      "Could not reach the backend. Check that it is running and reachable.",
      0,
    );
  }

  if (!response.ok) {
    const body = await parseJsonSafely(response);
    const { message, code, retryAfterSeconds } = parseErrorBody(
      body,
      `Request failed with status ${response.status}.`,
    );
    throw new ApiError(message, response.status, code, retryAfterSeconds);
  }

  return (await response.json()) as TResponse;
}

/**
 * POST /query. `signal` lets a caller abort an in-flight request — the
 * query hook (see hooks/useQuery.ts) uses this to cancel a stale request
 * when the user submits a new question before the previous one finished,
 * so a slow first answer can never overwrite a faster second one.
 */
export function postQuery(body: QueryRequest, signal?: AbortSignal): Promise<QueryResponse> {
  return request<QueryResponse>(
    "/query",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
    signal,
  );
}

/** GET /schema. Cheap and side-effect-free (see the backend route's own
 * docstring for why) — safe to call once on app load. */
export function getSchema(signal?: AbortSignal): Promise<SchemaResponse> {
  return request<SchemaResponse>("/schema", { method: "GET" }, signal);
}

/** GET /health/db. Always resolves (the backend answers 200 whether or
 * not the database itself is reachable — see that route's docstring);
 * the real liveness result is in the response body's `connected` field,
 * not the HTTP status. Safe to call on a short poll interval. */
export function getDatabaseHealth(signal?: AbortSignal): Promise<DatabaseHealth> {
  return request<DatabaseHealth>("/health/db", { method: "GET" }, signal);
}
