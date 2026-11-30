import { useEffect, useRef, useState } from "react";
import { ApiError, getSchema } from "../api/client";
import type { SchemaResponse } from "../api/types";

export interface UseSchemaResult {
  schema: SchemaResponse | null;
  loading: boolean;
  error: string | null;
  /** Re-runs the fetch — exposed so a visible "Retry" control (not a
   * silent background poll) can recover from a transient failure. */
  reload: () => void;
}

/**
 * Fetches GET /schema once on mount (and again on `reload`). A ref holds
 * the in-flight request's AbortController so an unmount — or a fast
 * reload click — cancels the previous fetch instead of leaving it to
 * resolve into a component that's no longer there to receive it.
 */
export function useSchema(): UseSchemaResult {
  const [schema, setSchema] = useState<SchemaResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    controllerRef.current = controller;
    setLoading(true);
    setError(null);

    getSchema(controller.signal)
      .then((result) => {
        setSchema(result);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        const message = err instanceof ApiError ? err.message : "Could not load the schema.";
        setError(message);
        setLoading(false);
      });

    return () => controller.abort();
  }, [reloadToken]);

  return {
    schema,
    loading,
    error,
    reload: () => setReloadToken((token) => token + 1),
  };
}
