import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { SendIcon } from "../icons/Icons";
import styles from "./QueryInput.module.css";

/** A sanity cap on question length, enforced client-side only as UX
 * hygiene (stops someone from pasting a wall of text into a single-line
 * concept). It is NOT a security boundary — the backend's SQL guardrails
 * (app.core.sql_safety) are what actually keep the database safe, and
 * they apply regardless of what reaches them. */
const MAX_QUESTION_LENGTH = 500;

interface QueryInputProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (question: string) => void;
  loading: boolean;
}

/**
 * The primary interaction point (doc section 6): an auto-growing
 * textarea so a longer question never clips, Enter submits, Shift+Enter
 * inserts a newline. A controlled component — `value` is owned by the
 * parent (App) so a suggested-question click and a submitted question
 * read from the exact same source of truth.
 *
 * Forwards a ref to the underlying textarea (not a wrapper div) so App's
 * "New question" handler can call .focus() on the real focusable element
 * — part of this phase's accessibility pass: a keyboard/screen-reader
 * user who resets the form lands back in the input, not stranded on the
 * button they just activated.
 */
export const QueryInput = forwardRef<HTMLTextAreaElement, QueryInputProps>(function QueryInput(
  { value, onChange, onSubmit, loading },
  forwardedRef,
) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(forwardedRef, () => textareaRef.current as HTMLTextAreaElement);

  // Resets the textarea's height when `value` is cleared from outside
  // this component (a suggested-question pick that then gets submitted,
  // or the "New question" reset in App) — otherwise a grown textarea
  // would stay tall even once it's empty again.
  useEffect(() => {
    if (value === "" && textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  }, [value]);

  function autoResize(el: HTMLTextAreaElement) {
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }

  function handleChange(event: ChangeEvent<HTMLTextAreaElement>) {
    const next = event.target.value.slice(0, MAX_QUESTION_LENGTH);
    onChange(next);
    autoResize(event.target);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!loading) onSubmit(value);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!loading) onSubmit(value);
  }

  const remaining = MAX_QUESTION_LENGTH - value.length;
  const canSubmit = value.trim().length > 0 && !loading;

  return (
    <section className={styles.section}>
      <form onSubmit={handleSubmit} className={styles.form}>
        <div className={styles.textareaWrap}>
          <label htmlFor="agent-question" className="sr-only">
            Ask a question about your data
          </label>
          <textarea
            id="agent-question"
            ref={textareaRef}
            className={styles.textarea}
            placeholder="Ask anything about your database…"
            value={value}
            onChange={handleChange}
            onKeyDown={handleKeyDown}
            disabled={loading}
            rows={1}
            maxLength={MAX_QUESTION_LENGTH}
          />
        </div>
        <button type="submit" className={styles.button} disabled={!canSubmit}>
          <SendIcon width={15} height={15} />
          {loading ? "Asking…" : "Ask"}
        </button>
      </form>
      <div className={styles.hint}>
        <span>
          <span className={styles.kbd}>Enter ↵</span> to ask ·{" "}
          <span className={styles.kbd}>Shift + Enter</span> for a new line
        </span>
        {remaining <= 80 && <span>{remaining} characters left</span>}
      </div>
    </section>
  );
});
