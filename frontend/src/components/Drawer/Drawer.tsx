import { useEffect, useRef, type ReactNode } from "react";
import { XIcon } from "../icons/Icons";
import styles from "./Drawer.module.css";

interface DrawerProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
}

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * A mobile/tablet-only off-canvas panel for the schema explorer and
 * suggested questions (App.tsx renders their shared content here instead
 * of in the sidebar below the ~860px breakpoint, rather than permanently
 * pushing the query/results column down the page on a small screen). Pure
 * CSS transform + opacity for the slide-in and backdrop fade — no
 * animation library — and the project's existing global
 * prefers-reduced-motion rule (styles/global.css) already disables both
 * for anyone who's asked for that.
 *
 * Accessible by construction: role="dialog" + aria-modal so assistive
 * tech treats this as a modal layer, Escape and a backdrop click both
 * close it, Tab/Shift+Tab are trapped to the panel's own focusable
 * elements while it's open, and whatever had focus before opening gets
 * it back on close — so a keyboard or screen-reader user is never
 * dropped at the top of the page or left focused on a now-hidden
 * trigger button.
 */
export function Drawer({ open, onClose, title, children }: DrawerProps) {
  const panelRef = useRef<HTMLDivElement>(null);
  const previouslyFocused = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;

    previouslyFocused.current = document.activeElement as HTMLElement | null;
    const panel = panelRef.current;
    panel?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR)?.focus();

    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
        return;
      }
      if (event.key !== "Tab" || !panel) return;

      const focusable = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
      if (focusable.length === 0) return;
      const first = focusable[0]!;
      const last = focusable[focusable.length - 1]!;

      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = originalOverflow;
      previouslyFocused.current?.focus();
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className={styles.overlay}>
      <div className={styles.backdrop} onClick={onClose} aria-hidden="true" />
      <div ref={panelRef} className={styles.panel} role="dialog" aria-modal="true" aria-label={title}>
        <div className={styles.panelHeader}>
          <span className={styles.panelTitle}>{title}</span>
          <button type="button" className={styles.closeButton} onClick={onClose} aria-label="Close">
            <XIcon width={16} height={16} />
          </button>
        </div>
        <div className={styles.panelBody}>{children}</div>
      </div>
    </div>
  );
}
