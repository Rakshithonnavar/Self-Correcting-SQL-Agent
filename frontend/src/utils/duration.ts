/**
 * Formats a duration in milliseconds for display in the execution trace
 * (Step 9 Phase 2). Purely a presentation helper: it never estimates,
 * rounds up from nothing, or invents a number — the caller must always
 * pass a value the backend actually measured with a monotonic clock
 * (ExecutionTrace.stages[].duration_ms / attempts[].duration_ms /
 * total_duration_ms). This function only decides how to *display* a real
 * number, never what that number is.
 */
export function formatDuration(ms: number): string {
  if (ms < 1000) {
    return `${Math.round(ms)} ms`;
  }
  return `${(ms / 1000).toFixed(2)} s`;
}
