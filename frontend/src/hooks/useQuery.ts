import { useCallback, useRef, useState } from "react";
import { ApiError, postQuery } from "../api/client";
import type { QueryResponse } from "../api/types";

export type QueryStatus = "idle" | "loading" | "success" | "error";

export interface UseQueryState {
  status: QueryStatus;
  question: string;
  data: QueryResponse | null;
  /** A transport/HTTP-level error (network failure, 429, 503, ...) —
   * distinct from `data.error`, which is the backend's own "every
   * correction attempt failed" result, still a 200 response (see
   * routes_query.py's docstring: a failing query is not an HTTP error). */
  errorMessage: string | null;
}

export interface UseQueryResult extends UseQueryState {
  submit: (question: string) => void;
  reset: () => void;
}

const initialState: UseQueryState = {
  status: "idle",
  question: "",
  data: null,
  errorMessage: null,
};

/**
 * Owns submitting a question to POST /query and the resulting state
 * machine (idle -> loading -> success | error). A ref holds the
 * in-flight request's AbortController so that submitting a second
 * question before the first one's response arrives cancels the first
 * request — otherwise a slow first answer could resolve after a faster
 * second one and overwrite it with stale data, a real race condition for
 * an endpoint whose latency varies with how many self-correction
 * attempts the agent needs.
 */
export function useQuery(): UseQueryResult {
  const [state, setState] = useState<UseQueryState>(initialState);
  const controllerRef = useRef<AbortController | null>(null);

  const submit = useCallback((question: string) => {
    const trimmed = question.trim();
    if (!trimmed) {
      return;
    }

    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;

    setState({ status: "loading", question: trimmed, data: null, errorMessage: null });

    postQuery({ question: trimmed }, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setState({ status: "success", question: trimmed, data, errorMessage: null });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") {
          return; // superseded by a newer submission; not a user-visible error
        }
        const message =
          err instanceof ApiError ? err.message : "Something went wrong reaching the agent.";
        setState({ status: "error", question: trimmed, data: null, errorMessage: message });
      });
  }, []);

  const reset = useCallback(() => {
    controllerRef.current?.abort();
    setState(initialState);
  }, []);

  return { ...state, submit, reset };
}
