import { XIcon } from "../icons/Icons";
import styles from "./StateViews.module.css";

export function EmptyState() {
  return (
    <section className={styles.emptyState}>
      <svg
        width="28"
        height="28"
        viewBox="0 0 24 24"
        fill="none"
        className={styles.emptyIcon}
        aria-hidden="true"
        style={{ margin: "0 auto 10px" }}
      >
        <path
          d="M12 3v3M12 18v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M3 12h3M18 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
        <circle cx="12" cy="12" r="4" stroke="currentColor" strokeWidth="1.6" />
      </svg>
      <p className={styles.emptyTitle}>Ask a question in plain English, or pick one from the left.</p>
      <p className={styles.emptySubtitle}>
        The agent writes SQL, runs it, and fixes its own mistakes if the first attempt fails.
      </p>
    </section>
  );
}

export function LoadingState() {
  return (
    <section className={styles.loadingState} role="status" aria-live="polite">
      <div className={styles.dots} aria-hidden="true">
        <span className={styles.dot} style={{ animationDelay: "0s" }} />
        <span className={styles.dot} style={{ animationDelay: "0.15s" }} />
        <span className={styles.dot} style={{ animationDelay: "0.3s" }} />
      </div>
      <span className={styles.loadingText}>Generating SQL and validating against your schema…</span>
    </section>
  );
}

interface ErrorStateProps {
  message: string;
  onRetry?: () => void;
}

/** For a transport/HTTP-level failure (network error, 429, 503) — distinct
 * from the backend reporting that every self-correction attempt failed,
 * which is a normal 200 response rendered by the results view instead
 * (see App.tsx), with its own error text and attempt history. */
export function ErrorState({ message, onRetry }: ErrorStateProps) {
  return (
    <section className={styles.errorState} role="alert">
      <XIcon width={16} height={16} className={styles.errorIcon} />
      <div>
        <p className={styles.errorTitle}>Could not get an answer</p>
        <p className={styles.errorMessage}>{message}</p>
        {onRetry && (
          <button type="button" className={styles.retryButton} onClick={onRetry}>
            Try again
          </button>
        )}
      </div>
    </section>
  );
}

/** A lightweight skeleton for the schema panel's first load, rather than
 * a blank area (doc section 11's "skeleton loaders instead of blank
 * waiting areas") — purely decorative placeholder bars, never a guess at
 * real table names. */
export function SchemaSkeleton() {
  return (
    <div className={styles.skeletonTable} aria-hidden="true">
      {[90, 70, 85, 60, 75].map((width, index) => (
        <div key={index} className={styles.skeletonLine} style={{ width: `${width}%` }} />
      ))}
    </div>
  );
}
