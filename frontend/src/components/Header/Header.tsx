import { DatabaseIcon, GitHubIcon } from "../icons/Icons";
import styles from "./Header.module.css";

export type ConnectionStatus = "connecting" | "connected" | "error";

interface HeaderProps {
  connectionStatus: ConnectionStatus;
  dialect: string | null;
  githubUrl?: string;
}

const STATUS_COPY: Record<ConnectionStatus, string> = {
  connecting: "Connecting…",
  connected: "Connected",
  error: "Connection failed",
};

/**
 * The connection pill reflects the real GET /schema request's outcome
 * (see hooks/useSchema.ts) — never a hardcoded "Connected" string. If the
 * schema fetch is still in flight or failed, that is exactly what this
 * shows, per the project's own rule against faking live status.
 */
export function Header({ connectionStatus, dialect, githubUrl }: HeaderProps) {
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
      ? `Connected · ${dialect === "postgres" ? "PostgreSQL" : dialect}`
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
        <span className={`${styles.pill} ${styles.envLabel}`}>DEMO DATABASE</span>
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
