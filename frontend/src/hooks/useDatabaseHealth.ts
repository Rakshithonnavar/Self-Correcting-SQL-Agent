import { useEffect, useState } from "react";
import { getDatabaseHealth } from "../api/client";

export type DatabaseHealthStatus = "connecting" | "connected" | "error";

export interface UseDatabaseHealthResult {
  status: DatabaseHealthStatus;
  /** Real, measured round-trip time from the most recent successful
   * check — null whenever there isn't one yet, or the database wasn't
   * reachable on the last check. Never estimated or carried over from a
   * stale check. */
  latencyMs: number | null;
  error: string | null;
}

const DEFAULT_POLL_INTERVAL_MS = 15_000;

/**
 * Polls GET /health/db on a fixed interval and reports the real, current
 * liveness of the connected database — not the one-time outcome of the
 * initial GET /schema fetch (hooks/useSchema.ts), which can go stale the
 * moment the database drops after the page has already loaded.
 *
 * Uses a self-scheduling setTimeout chain, not setInterval: each poll only
 * schedules the next one once it has actually finished, so a slow request
 * can never overlap with the next tick. Only one request is ever in
 * flight; an unmount (or a React Strict Mode double-invoke) aborts
 * whatever is pending via the same AbortController the request hook
 * pattern elsewhere in this app (useSchema, useQuery) already uses.
 */
export function useDatabaseHealth(
  pollIntervalMs: number = DEFAULT_POLL_INTERVAL_MS,
): UseDatabaseHealthResult {
  const [status, setStatus] = useState<DatabaseHealthStatus>("connecting");
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timeoutId: ReturnType<typeof setTimeout> | undefined;
    const controllerRef: { current: AbortController | null } = { current: null };

    async function poll() {
      const controller = new AbortController();
      controllerRef.current = controller;

      try {
        const health = await getDatabaseHealth(controller.signal);
        if (cancelled) return;

        if (health.connected) {
          setStatus("connected");
          setLatencyMs(health.latency_ms);
          setError(null);
        } else {
          setStatus("error");
          setLatencyMs(null);
          setError(health.error ?? "Could not connect to the database.");
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        setStatus("error");
        setLatencyMs(null);
        setError("Could not reach the backend to check the database connection.");
      } finally {
        if (!cancelled) {
          timeoutId = setTimeout(poll, pollIntervalMs);
        }
      }
    }

    void poll();

    return () => {
      cancelled = true;
      controllerRef.current?.abort();
      if (timeoutId) clearTimeout(timeoutId);
    };
  }, [pollIntervalMs]);

  return { status, latencyMs, error };
}
