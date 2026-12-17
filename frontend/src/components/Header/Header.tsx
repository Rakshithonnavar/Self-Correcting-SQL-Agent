import { DatabaseIcon, GitHubIcon } from "../icons/Icons";
import styles from "./Header.module.css";

export type ConnectionStatus = "connecting" | "connected" | "error";

interface HeaderProps {
  connectionStatus: ConnectionStatus;
  dialect: string | null;
  githubUrl?: string;
  /** Real round-trip latency from the live GET /health/db poll
   * (hooks/useDatabaseHealth.ts) — shown only when connected and only
   * when an actual check has returned one; omitted entirely otherwise,
   * never a placeholder number. */
  latencyMs?: number | null;
  /** The real, connected database's name (hooks/useDatabaseHealth.ts,
   * sourced from GET /health/db's `database` field — never a raw
   * connection string, so it can never carry a credential). Replaces a
   * previous hardcoded "DEMO DATABASE" label: whatever database this
   * deployment is actually pointed at — the project's own demo database,
   * or someone else's, if this app is ever pointed at a different
   * DATABASE_URL — is what gets shown. Falls back to a neutral "DATABASE"
   * label (never a fabricated name) while this hasn't resolved yet. */
  databaseName?: string | null;
}

const STATUS_COPY: Record<ConnectionStatus, string> = {
  connecting: "Connecting…",
  connected: "Connected",
  error: "Connection failed",
};

/**
 * The connection pill reflects real, measured outcomes — never a
 * hardcoded "Connected" string. Initial load state comes from GET
 * /schema (hooks/useSchema.ts); once that succeeds, App.tsx hands off to
 * the live GET /health/db poll (hooks/useDatabaseHealth.ts) so the pill
 * keeps reflecting reality if the database drops afterward, rather than
 * staying frozen on whatever the first load happened to see. The
 * latency, when shown, is this same poll's real round-trip time. The
 * database-name pill is this same poll's real `database` field too —
 * never a hardcoded project name — so this header looks correct for
 * whatever database a given deployment is actually pointed at.
 */
export function Header({
  connectionStatus,
  dialect,
  githubUrl,
  latencyMs,
  databaseName,
}: HeaderProps) {
  const pillClass =
    connectionStatus === "connected"
      ? styles.pillConnected
      : connectionStatus === "error"
        ? styles.pillError
        : styles.pillConnecting;
  const dotClass =
    connectionStatus === "connected"
      ? styles.dotConnected
      : connectionStatus === "error"
        ? styles.dotError
        : styles.dotConnecting;

  const label =
    connectionStatus === "connected" && dialect
      ? `Connected · ${dialect === "postgres" ? "PostgreSQL" : dialect}` +
        (typeof latencyMs === "number" ? ` · ${Math.round(latencyMs)} ms` : "")
      : STATUS_COPY[connectionStatus];

  return (
    <header className={styles.header}>
      <div className={styles.brand}>
        <div className={styles.logoMark} aria-hidden="true">
          <DatabaseIcon width={17} height={17} />
        </div>
        <div className={styles.nameBlock}>
          <span className={styles.productName}>SQLPilot</span>
          <span className={styles.subtitle}>Self-correcting SQL agent</span>
        </div>
      </div>

      <div className={styles.badges}>
        <span className={`${styles.pill} ${styles.envLabel}`}>
          {databaseName ? databaseName.toUpperCase() : "DATABASE"}
        </span>
        <span className={`${styles.pill} ${styles.readOnlyLabel}`}>READ-ONLY</span>
        <span className={`${styles.pill} ${pillClass}`} role="status">
          <span className={`${styles.dot} ${dotClass}`} aria-hidden="true" />
          {label}
        </span>
        {githubUrl && (
          <a
            href={githubUrl}
            target="_blank"
            rel="noreferrer noopener"
            aria-label="View source on GitHub"
            title="View source on GitHub"
            className={styles.iconButton}
          >
            <GitHubIcon width={17} height={17} />
          </a>
        )}
      </div>
    </header>
  );
}
