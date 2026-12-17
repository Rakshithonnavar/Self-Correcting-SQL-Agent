import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useDatabaseHealth } from "../hooks/useDatabaseHealth";

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

const CONNECTED_BODY = {
  connected: true,
  database: "neondb",
  dialect: "postgresql",
  latency_ms: 42,
  error: null,
};

const DISCONNECTED_BODY = {
  connected: false,
  database: "neondb",
  dialect: "postgresql",
  latency_ms: 1200,
  error: "Could not connect to the database.",
};

describe("useDatabaseHealth", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("starts in the connecting state before any check resolves", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));

    const { result } = renderHook(() => useDatabaseHealth(15_000));
    expect(result.current.status).toBe("connecting");
    expect(result.current.latencyMs).toBeNull();
  });

  it("reports connected with the real latency once the first check succeeds", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(CONNECTED_BODY)));

    const { result } = renderHook(() => useDatabaseHealth(15_000));

    await waitFor(() => expect(result.current.status).toBe("connected"));
    expect(result.current.latencyMs).toBe(42);
    expect(result.current.databaseName).toBe("neondb");
    expect(result.current.error).toBeNull();
  });

  it("reports an error, with no latency, when the backend says the database is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(DISCONNECTED_BODY)));

    const { result } = renderHook(() => useDatabaseHealth(15_000));

    await waitFor(() => expect(result.current.status).toBe("error"));
    expect(result.current.latencyMs).toBeNull();
    expect(result.current.error).toBe("Could not connect to the database.");
  });

  it("still reports the configured database name on a failed check - it's a config fact, not a liveness measurement", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(DISCONNECTED_BODY)));

    const { result } = renderHook(() => useDatabaseHealth(15_000));

    await waitFor(() => expect(result.current.status).toBe("error"));
    expect(result.current.databaseName).toBe("neondb");
  });

  it("reports an error when the request itself fails (backend/network unreachable)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    const { result } = renderHook(() => useDatabaseHealth(15_000));

    await waitFor(() => expect(result.current.status).toBe("error"));
    expect(result.current.latencyMs).toBeNull();
  });

  it("never fabricates a database name when no response has ever arrived", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => {})));

    const { result } = renderHook(() => useDatabaseHealth(15_000));
    expect(result.current.databaseName).toBeNull();
  });

  it("keeps the last-known database name across a request that never got a response at all", async () => {
    vi.useFakeTimers();
    let call = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => {
        call += 1;
        if (call === 1) return Promise.resolve(jsonResponse(CONNECTED_BODY));
        return Promise.reject(new TypeError("Failed to fetch"));
      }),
    );

    const { result } = renderHook(() => useDatabaseHealth(1_000));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0); // call 1: connected, records the name
    });
    expect(result.current.databaseName).toBe("neondb");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000); // call 2: the backend itself is unreachable
    });
    expect(result.current.status).toBe("error");
    // The name came from config, not this failed liveness check, so a
    // request that never got a response at all doesn't erase it.
    expect(result.current.databaseName).toBe("neondb");
  });

  it("polls again after the interval elapses and reflects a changed status", async () => {
    // vi.waitFor()'s own internal retry loop relies on real timers, so it
    // never fires once fake timers are active — advanceTimersByTimeAsync
    // (which flushes pending microtasks as it goes) is used instead of
    // waitFor for every assertion in this test and the next one.
    vi.useFakeTimers();
    let call = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => {
        call += 1;
        return Promise.resolve(jsonResponse(call === 1 ? CONNECTED_BODY : DISCONNECTED_BODY));
      }),
    );

    const { result } = renderHook(() => useDatabaseHealth(1_000));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0); // flush the initial poll() call's own fetch
    });
    expect(result.current.status).toBe("connected");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000); // fire the scheduled next poll
    });
    expect(result.current.status).toBe("error");
    expect(call).toBeGreaterThanOrEqual(2);
  });

  // RCA: the header pill could show "Connection failed" for up to a full
  // poll interval after a purely transient hiccup had already passed —
  // long enough to span an entirely successful query asked in the
  // meantime. Fix: re-check much sooner than the normal interval right
  // after an error, so a real recovery shows up in a few seconds.
  // RETRY_AFTER_ERROR_MS mirrors the hook's own internal constant.
  const RETRY_AFTER_ERROR_MS = 3_000;

  it("re-checks sooner than the normal poll interval after an error, not after the full interval", async () => {
    vi.useFakeTimers();
    let call = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => {
        call += 1;
        return Promise.resolve(jsonResponse(DISCONNECTED_BODY));
      }),
    );

    // A long normal interval — if the fix weren't in place, the next
    // poll wouldn't fire until this elapses.
    renderHook(() => useDatabaseHealth(15_000));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0); // first poll: reports error
    });
    expect(call).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(RETRY_AFTER_ERROR_MS);
    });
    // A second check already happened, well before the 15s normal interval.
    expect(call).toBe(2);
  });

  it("falls back to the normal poll interval again once a check succeeds", async () => {
    vi.useFakeTimers();
    let call = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(() => {
        call += 1;
        // error, then recovered, then would-be-premature re-checks should NOT happen
        return Promise.resolve(jsonResponse(call === 1 ? DISCONNECTED_BODY : CONNECTED_BODY));
      }),
    );

    const { result } = renderHook(() => useDatabaseHealth(15_000));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0); // call 1: error
    });
    expect(result.current.status).toBe("error");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(RETRY_AFTER_ERROR_MS); // call 2: recovers
    });
    expect(result.current.status).toBe("connected");
    expect(call).toBe(2);

    // Now back on the normal (long) cadence — a short wait should NOT
    // trigger another call.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(RETRY_AFTER_ERROR_MS);
    });
    expect(call).toBe(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
    expect(call).toBe(3);
  });

  it("stops polling once unmounted", async () => {
    vi.useFakeTimers();
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(CONNECTED_BODY));
    vi.stubGlobal("fetch", fetchMock);

    const { unmount } = renderHook(() => useDatabaseHealth(1_000));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    unmount();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
