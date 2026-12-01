import { useState } from "react";
import styles from "./App.module.css";
import { ExecutionTrace } from "./components/ExecutionTrace/ExecutionTrace";
import { Header } from "./components/Header/Header";
import { QueryInput } from "./components/QueryInput/QueryInput";
import { ResultsTable } from "./components/ResultsTable/ResultsTable";
import { SchemaExplorer } from "./components/SchemaExplorer/SchemaExplorer";
import { SqlPanel } from "./components/SqlPanel/SqlPanel";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  SchemaSkeleton,
} from "./components/StateViews/StateViews";
import type { SuggestedCategory } from "./components/SuggestedQuestions/SuggestedQuestions";
import { SuggestedQuestions } from "./components/SuggestedQuestions/SuggestedQuestions";
import { CheckIcon } from "./components/icons/Icons";
import { useQuery } from "./hooks/useQuery";
import { useSchema } from "./hooks/useSchema";

const GITHUB_URL = "https://github.com/";

const SUGGESTED_CATEGORIES: SuggestedCategory[] = [
  {
    label: "Security insights",
    questions: [
      "How many critical vulnerabilities are currently open?",
      "Which assets have critical vulnerabilities with no remediation?",
    ],
  },
  {
    label: "Asset discovery",
    questions: [
      "List all production assets",
      "Which assets have no scan in the last 30 days?",
    ],
  },
  {
    label: "Vulnerability analysis",
    questions: ["What are the top 5 assets by vulnerability count?"],
  },
  {
    label: "Scan history",
    questions: ["What was the result of the most recent scan?"],
  },
];

export default function App() {
  const { schema, loading: schemaLoading, error: schemaError, reload: reloadSchema } = useSchema();
  const { status, data, errorMessage, submit, reset } = useQuery();
  const [questionDraft, setQuestionDraft] = useState("");

  const connectionStatus = schemaError ? "error" : schemaLoading ? "connecting" : "connected";

  function handlePick(question: string) {
    setQuestionDraft(question);
    submit(question);
  }

  function handleSubmit(question: string) {
    submit(question);
  }

  function handleNewQuestion() {
    reset();
    setQuestionDraft("");
  }

  const isBusy = status === "loading";

  return (
    <div className={styles.page}>
      <Header
        connectionStatus={connectionStatus}
        dialect={schema?.dialect ?? null}
        githubUrl={GITHUB_URL}
      />

      <div className={styles.body}>
        <aside className={styles.sidebar}>
          {schemaError ? (
            <ErrorState message={schemaError} onRetry={reloadSchema} />
          ) : schemaLoading ? (
            <section className={styles.schemaSkeletonCard}>
              <SchemaSkeleton />
            </section>
          ) : (
            <SchemaExplorer tables={schema?.tables ?? []} />
          )}

          <SuggestedQuestions
            categories={SUGGESTED_CATEGORIES}
            onPick={handlePick}
            disabled={isBusy}
          />
        </aside>

        <main className={styles.main}>
          <QueryInput
            value={questionDraft}
            onChange={setQuestionDraft}
            onSubmit={handleSubmit}
            loading={isBusy}
          />

          {status === "idle" && <EmptyState />}
          {status === "loading" && <LoadingState />}
          {status === "error" && (
            <ErrorState
              message={errorMessage ?? "Something went wrong."}
              onRetry={() => submit(questionDraft)}
            />
          )}

          {status === "success" && data && (
            <>
              <div className={styles.resultHeader}>
                <p className={styles.questionLabel} title={data.question}>
                  “{data.question}”
                </p>
                <button type="button" className={styles.newQuestionButton} onClick={handleNewQuestion}>
                  New question
                </button>
              </div>

              <SqlPanel sql={data.sql} />

              <ExecutionTrace trace={data.trace} />

              {data.error ? (
                <ErrorState
                  message={`${data.error} (after ${data.attempts} attempt${data.attempts === 1 ? "" : "s"})`}
                />
              ) : (
                <>
                  <ResultsTable
                    question={data.question}
                    columns={data.columns}
                    rows={data.rows}
                    rowCount={data.row_count}
                    truncated={data.truncated}
                  />
                  <div className={styles.summaryRow}>
                    <span className={styles.summaryOk}>
                      <CheckIcon width={12} height={12} />
                      Resolved after {data.attempts} attempt{data.attempts === 1 ? "" : "s"}
                    </span>
                    {data.zero_rows && <span>The query ran successfully and returned no rows.</span>}
                  </div>
                </>
              )}
            </>
          )}
        </main>
      </div>

      <footer className={styles.footer}>
        Portfolio project · FastAPI + Gemini + PostgreSQL (Neon) · self-correcting on every query
      </footer>
    </div>
  );
}
