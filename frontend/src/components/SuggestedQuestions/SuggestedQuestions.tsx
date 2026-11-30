import { SendIcon } from "../icons/Icons";
import styles from "./SuggestedQuestions.module.css";

export interface SuggestedCategory {
  label: string;
  questions: string[];
}

interface SuggestedQuestionsProps {
  categories: SuggestedCategory[];
  onPick: (question: string) => void;
  disabled: boolean;
}

/**
 * Static example questions, grouped by category (doc section 8). These
 * are suggestions a person can click, not canned answers: clicking one
 * calls the exact same `onPick` -> submit path as typing a question and
 * pressing Ask, so every response shown is a real round trip to the
 * backend — never a pre-baked result for a "known" question.
 */
export function SuggestedQuestions({ categories, onPick, disabled }: SuggestedQuestionsProps) {
  return (
    <section className={styles.section} aria-labelledby="suggested-questions-heading">
      <h2 id="suggested-questions-heading" className={styles.heading}>
        Try asking
      </h2>
      <p className={styles.subtext}>Click a question to send it to the agent</p>

      {categories.map((category) => (
        <div className={styles.category} key={category.label}>
          <p className={styles.categoryLabel}>{category.label}</p>
          <div className={styles.list}>
            {category.questions.map((question) => (
              <button
                key={question}
                type="button"
                className={styles.item}
                onClick={() => onPick(question)}
                disabled={disabled}
              >
                <SendIcon width={12} height={12} className={styles.itemIcon} />
                <span>{question}</span>
              </button>
            ))}
          </div>
        </div>
      ))}
    </section>
  );
}
