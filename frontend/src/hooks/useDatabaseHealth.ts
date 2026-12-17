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
  /** The real database name the backend is configured against (GET
   * /health/db's `database` field, read off the connection's own URL —
   * see api/types.ts's DatabaseHealth docstring). Unlike latencyMs, this
   * is a static configuration fact rather than a live measurement, so it
   * is kept from the last response that actually returned one (connected
   * or not) instead of being cleared on every poll - a transient
   * connectivity error doesn't make the configured database's name any
   * less true. Only a request that never got a response at all (the
   * backend itself unreachable) leaves it unchanged; it starts out null
   * before the first response ever arrives. */
  databaseName: string | null;
  error: string | null;
}

const DEFAULT_POLL_INTERVAL_MS = 15_000;
// RCA follow-up (found after this hook shipped): the header pill could
// show "Connection failed" for up to a full poll interval after a purely
// transient hiccup had already passed — long enough to span an
// entirely successful query asked in the meantime. The backend side of
// the fix (app/core/health.py) now retries once internally before
// reporting disconnected at all; this constant is the other half; once
// a check *does* come back as an error, re-check much sooner than the
// normal cadence, so a real recovery is reflected in a few seconds
// instead of up to DEFAULT_POLL_INTERVAL_MS later. Falls back to the
// normal interval again as soon as a check succeeds.
const RETRY_AFTER_ERROR_MS = 3_000;

/**
 * Polls GET /health/db and reports the real, current liveness of the
 * connected database — not the one-time outcome of the initial GET
 * /schema fetch (hooks/useSchema.ts), which can go stale the moment the
 * database drops after the page has already loaded.
 *
 * Uses a self-scheduling setTimeout chain, not setInterval: each poll only
 * schedules the next one once it has actually finished, so a slow request
 * can never overlap with the next tick. Only one request is ever in
 * flight; an unmount (or a React Strict Mode double-invoke) aborts
 * whatever is pending via the same AbortController the request hook
 * pattern elsewhere in this app (useSchema, useQuery) already uses. The
 * delay before the *next* poll is RETRY_AFTER_ERROR_MS right after a
 * failure, and pollIntervalMs otherwise — see RETRY_AFTER_ERROR_MS above.
 */
export function useDatabaseHealth(
  pollIntervalMs: number = DEFAULT_POLL_INTERVAL_MS,
): UseDatabaseHealthResult {
  const [status, setStatus] = useState<DatabaseHealthStatus>("connecting");
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [databaseName, setDatabaseName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timeoutId: ReturnType<typeof setTimeout> | undefined;
    const controllerRef: { current: AbortController | null } = { current: null };

    async function poll() {
      const controller = new AbortController();
      controllerRef.current = controller;
      let succeeded = false;

      try {
        const health = await getDatabaseHealth(controller.signal);
        if (cancelled) return;

        // The database name is a configuration fact, not a liveness
        // measurement - the backend reports it whether or not this
        // particular check could reach the database, so it's recorded
        // either way rather than only on the "connected" branch below.
        setDatabaseName(health.database);

        if (health.connected) {
          setStatus("connected");
          setLatencyMs(health.latency_ms);
          setError(null);
          succeeded = true;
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
          timeoutId = setTimeout(poll, succeeded ? pollIntervalMs : RETRY_AFTER_ERROR_MS);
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

  return { status, latencyMs, databaseName, error };
}
