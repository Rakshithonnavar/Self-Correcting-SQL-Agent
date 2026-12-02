import type { ExecutionTrace as ExecutionTraceData } from "../../api/types";
import { formatDuration } from "../../utils/duration";
import { CheckIcon, XIcon } from "../icons/Icons";
import styles from "./ExecutionTrace.module.css";

interface ExecutionTraceProps {
  trace: ExecutionTraceData;
}

/** Plain, literal labels for the real pipeline stages this request ran —
 * never a "tool call" framing borrowed from a different kind of agent, and
 * never a stage this request didn't actually perform (a key absent from
 * `trace.stages` just doesn't render a row, rather than falling back to
 * its raw name here, which would already be a reasonable label anyway). */
const STAGE_LABELS: Record<string, string> = {
  schema_introspection: "Schema introspection",
  table_selection: "Table selection",
  sample_value_population: "Sample-value sampling",
};

/** Labels for what a correction-loop attempt actually was found to be, by
 * the real exception the backend caught (or the real success) — see
 * backend/app/core/correction_loop.py's _STAGE_BY_ERROR_TYPE, which this
 * mirrors one-to-one. */
const ATTEMPT_STAGE_LABELS: Record<string, string> = {
  success: "Succeeded",
  validation: "Rejected by a safety guardrail",
  execution: "Database rejected the query",
  timeout: "Query timed out",
};

/**
 * Renders the real, measured record of this exact request's pipeline run —
 * every stage, attempt, status, and timing here comes straight from the
 * backend's ExecutionTrace (routes_query.py), which only ever reports a
 * value it actually measured with a monotonic clock. This project's own
 * design principle (never show fabricated status or trace data) means this
 * component must never add a stage, guess a duration, or animate a status
 * that isn't already sitting in `trace` when this renders — there is no
 * loading/progressive reveal here because the whole request has already
 * finished by the time this mounts.
 *
 * Performance tuning (same phase) added `stage.cached`: a schema or
 * sample-value stage served from the backend's in-process cache instead
 * of a live database read. The badge only ever reflects that real flag —
 * it is never shown by guessing from a fast duration, since a live read
 * can legitimately be fast too (an uncached stage still shows its real,
 * possibly-small duration with no badge).
 */
export function ExecutionTrace({ trace }: ExecutionTraceProps) {
  return (
    <section className={styles.section} aria-label="Agent execution trace">
      <div className={styles.header}>
        <h2 className={styles.heading}>Execution trace</h2>
        <span className={styles.total}>{formatDuration(trace.total_duration_ms)} total</span>
      </div>
      <p className={styles.caption}>
        Real stages and timings measured for this request — nothing below is simulated.
      </p>
      <ol className={styles.timeline}>
        {trace.stages.map((stage) => (
          <li key={stage.name} className={styles.row}>
            <span className={styles.dotNeutral} aria-hidden="true" />
            <span className={styles.label}>
              {STAGE_LABELS[stage.name] ?? stage.name}
              {stage.cached && <span className={styles.cachedBadge}>cache hit</span>}
            </span>
            <span className={styles.duration}>{formatDuration(stage.duration_ms)}</span>
          </li>
        ))}
        {trace.attempts.map((attempt) => {
          const succeeded = attempt.stage === "success";
          return (
            <li key={attempt.attempt_number} className={styles.row}>
              <span
                className={succeeded ? styles.iconSuccess : styles.iconError}
                aria-hidden="true"
              >
                {succeeded ? (
                  <CheckIcon width={11} height={11} />
                ) : (
                  <XIcon width={11} height={11} />
                )}
              </span>
              <span className={styles.label}>
                Attempt {attempt.attempt_number} ·{" "}
                {ATTEMPT_STAGE_LABELS[attempt.stage] ?? attempt.stage}
              </span>
              <span className={styles.duration}>{formatDuration(attempt.duration_ms)}</span>
              {attempt.error && <span className={styles.errorText}>{attempt.error}</span>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
