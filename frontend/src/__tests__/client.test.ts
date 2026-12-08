import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, getDatabaseHealth, getSchema, postQuery } from "../api/client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api client", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("postQuery resolves with the parsed JSON body on success", async () => {
    const body = {
      question: "q",
      sql: "SELECT 1",
      columns: ["n"],
      rows: [{ n: 1 }],
      row_count: 1,
      error: null,
      attempts: 1,
      truncated: false,
      zero_rows: false,
      trace: {
        stages: [{ name: "schema_introspection", duration_ms: 1.2, cached: false }],
        attempts: [{ attempt_number: 1, stage: "success", duration_ms: 4.3, error: null }],
        total_duration_ms: 5.5,
      },
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(body)));

    const result = await postQuery({ question: "q" });
    expect(result).toEqual(body);
  });

  it("postQuery sends the question as a JSON POST body", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        question: "q",
        sql: "",
        columns: [],
        rows: [],
        row_count: 0,
        error: null,
        attempts: 1,
        truncated: false,
        zero_rows: true,
        trace: { stages: [], attempts: [], total_duration_ms: 0.4 },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await postQuery({ question: "how many assets?" });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("/query");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ question: "how many assets?" });
  });

  it("throws an ApiError carrying the backend's error code and message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { detail: { code: "llm_quota_exceeded", message: "Quota exceeded", retry_after_seconds: 60 } },
          429,
        ),
      ),
    );

    await expect(postQuery({ question: "q" })).rejects.toMatchObject({
      name: "ApiError",
      message: "Quota exceeded",
      status: 429,
      code: "llm_quota_exceeded",
      retryAfterSeconds: 60,
    });
  });

  it("falls back to a generic message when the error body is not the expected shape", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: [{ loc: ["body"] }] }, 422)));

    await expect(postQuery({ question: "q" })).rejects.toThrow(/status 422/);
  });

  it("wraps a network failure in an ApiError instead of letting it bubble up raw", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    const error = await postQuery({ question: "q" }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(0);
  });

  it("re-throws an AbortError as-is so callers can distinguish cancellation", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new DOMException("aborted", "AbortError")),
    );

    const error = await postQuery({ question: "q" }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(DOMException);
    expect((error as DOMException).name).toBe("AbortError");
  });

  it("getSchema issues a GET request to /schema", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ dialect: "sqlite", tables: [] }));
    vi.stubGlobal("fetch", fetchMock);

    const result = await getSchema();

    expect(result).toEqual({ dialect: "sqlite", tables: [] });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("/schema");
    expect(init.method).toBe("GET");
  });

  it("getDatabaseHealth issues a GET request to /health/db", async () => {
    const body = {
      connected: true,
      database: "neondb",
      dialect: "postgresql",
      latency_ms: 12.3,
      error: null,
    };
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(body));
    vi.stubGlobal("fetch", fetchMock);

    const result = await getDatabaseHealth();

    expect(result).toEqual(body);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain("/health/db");
    expect(init.method).toBe("GET");
  });

  it("getDatabaseHealth still resolves (not throws) on a 200 body reporting connected: false", async () => {
    // This endpoint's own contract (routes_health.py) is to always answer
    // 200 and let the body's `connected` field carry the real result —
    // the client must not treat that as an HTTP error.
    const body = {
      connected: false,
      database: "neondb",
      dialect: "postgresql",
      latency_ms: 980.1,
      error: "Could not connect to the database.",
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(body)));

    const result = await getDatabaseHealth();
    expect(result).toEqual(body);
  });
});
