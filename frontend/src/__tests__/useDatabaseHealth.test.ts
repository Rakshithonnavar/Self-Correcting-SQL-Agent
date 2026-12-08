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
    expect(result.current.error).toBeNull();
  });

  it("reports an error, with no latency, when the backend says the database is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(DISCONNECTED_BODY)));

    const { result } = renderHook(() => useDatabaseHealth(15_000));

    await waitFor(() => expect(result.current.status).toBe("error"));
    expect(result.current.latencyMs).toBeNull();
    expect(result.current.error).toBe("Could not connect to the database.");
  });

  it("reports an error when the request itself fails (backend/network unreachable)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    const { result } = renderHook(() => useDatabaseHealth(15_000));

    await waitFor(() => expect(result.current.status).toBe("error"));
    expect(result.current.latencyMs).toBeNull();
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
