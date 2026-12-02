import { useState } from "react";
import { tokenizeSql, type SqlToken } from "../../utils/sqlTokenizer";
import { CheckIcon, CopyIcon } from "../icons/Icons";
import styles from "./SqlPanel.module.css";

interface SqlPanelProps {
  sql: string;
}

const TOKEN_CLASS: Record<SqlToken["type"], string | undefined> = {
  keyword: styles.tokenKeyword,
  string: styles.tokenString,
  number: styles.tokenNumber,
  comment: styles.tokenComment,
  punctuation: undefined,
  plain: undefined,
};

/**
 * Displays the exact SQL string the backend returned
 * (QueryResponse.sql) — this is the agent's real, final, executed query,
 * never a reconstruction or a prettified rewrite. tokenizeSql() only
 * classifies characters for colour; it never changes a single one of
 * them, so what's shown is byte-for-byte what ran.
 */
export function SqlPanel({ sql }: SqlPanelProps) {
  const [copied, setCopied] = useState(false);
  const lines = sql.split("\n");

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(sql);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard access can be denied (permissions, non-HTTPS context,
      // an older browser) - fail silently rather than throwing in the
      // user's face over a convenience feature with no real consequence.
    }
  }

  return (
    <section className={styles.section}>
      <div className={styles.header}>
        <h2 className={styles.heading}>Generated SQL</h2>
        <button
          type="button"
          onClick={handleCopy}
          aria-label={copied ? "Copied to clipboard" : "Copy SQL to clipboard"}
          className={`${styles.copyButton} ${copied ? styles.copyButtonCopied : ""}`}
        >
          {copied ? <CheckIcon width={12} height={12} /> : <CopyIcon width={12} height={12} />}
          {copied ? "Copied" : "Copy"}
        </button>
        {/* Visually hidden, announced to screen readers only — the button's
            own aria-label already changes with `copied`, but that change
            alone isn't reliably announced by every screen reader unless
            it's inside a live region too. */}
        <span className="sr-only" role="status" aria-live="polite">
          {copied ? "Copied to clipboard" : ""}
        </span>
      </div>
      <div className={styles.codeWrap}>
        <div className={styles.lineNumbers} aria-hidden="true">
          {lines.map((_, index) => (
            <div key={index}>{index + 1}</div>
          ))}
        </div>
        <pre className={styles.code}>
          <code>
            {lines.map((line, lineIndex) => (
              <span key={lineIndex}>
                {tokenizeSql(line).map((token, tokenIndex) => {
                  const className = TOKEN_CLASS[token.type];
                  return className ? (
                    <span key={tokenIndex} className={className}>
                      {token.text}
                    </span>
                  ) : (
                    <span key={tokenIndex}>{token.text}</span>
                  );
                })}
                {lineIndex < lines.length - 1 ? "\n" : null}
              </span>
            ))}
          </code>
        </pre>
      </div>
    </section>
  );
}
