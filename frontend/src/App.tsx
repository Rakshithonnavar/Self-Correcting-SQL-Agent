import { useRef, useState } from "react";
import styles from "./App.module.css";
import { Drawer } from "./components/Drawer/Drawer";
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
import { CheckIcon, MenuIcon } from "./components/icons/Icons";
import { useDatabaseHealth } from "./hooks/useDatabaseHealth";
import { useMediaQuery } from "./hooks/useMediaQuery";
import { useQuery } from "./hooks/useQuery";
import { useSchema } from "./hooks/useSchema";

/** Matches App.module.css's own @media (max-width: 860px) breakpoint,
 * where the sidebar stops fitting next to the main column (doc section
 * 10's responsive-behavior table). Kept as one named constant instead of
 * a magic string repeated in both places, even though CSS and JS can't
 * literally share a value — if this breakpoint ever moves, it moves in
 * both files together instead of silently drifting apart. */
const SIDEBAR_DRAWER_BREAKPOINT = "(max-width: 860px)";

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
  const [drawerOpen, setDrawerOpen] = useState(false);
  const questionInputRef = useRef<HTMLTextAreaElement>(null);
  const isNarrowViewport = useMediaQuery(SIDEBAR_DRAWER_BREAKPOINT);
  const { status: dbHealthStatus, latencyMs, databaseName } = useDatabaseHealth();

  // The initial "connecting"/"connected" read comes from the one-shot
  // GET /schema fetch (useSchema) — the page's very first signal that a
  // database is reachable at all. Once that has succeeded, the live
  // GET /health/db poll (useDatabaseHealth) takes over: if the database
  // drops afterward, the pill reflects that real, current state instead
  // of staying frozen on the first load's outcome.
  const connectionStatus =
    schemaError || (!schemaLoading && dbHealthStatus === "error")
      ? "error"
      : schemaLoading
        ? "connecting"
        : "connected";

  function handlePick(question: string) {
    setQuestionDraft(question);
    submit(question);
    setDrawerOpen(false);
  }

  function handleSubmit(question: string) {
    submit(question);
  }

  function handleNewQuestion() {
    reset();
    setQuestionDraft("");
    // Send focus back to where the next question is typed, rather than
    // leaving it on the now-removed "New question" button (which a
    // keyboard/screen-reader user would otherwise be stranded on).
    questionInputRef.current?.focus();
  }

  const isBusy = status === "loading";

  const sidebarContent = (
    <>
      {schemaError ? (
        <ErrorState message={schemaError} onRetry={reloadSchema} />
      ) : schemaLoading ? (
        <section className={styles.schemaSkeletonCard}>
          <SchemaSkeleton />
        </section>
      ) : (
        <SchemaExplorer tables={schema?.tables ?? []} />
      )}

      <SuggestedQuestions categories={SUGGESTED_CATEGORIES} onPick={handlePick} disabled={isBusy} />
    </>
  );

  return (
    <div className={styles.page}>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <Header
        connectionStatus={connectionStatus}
        dialect={schema?.dialect ?? null}
        githubUrl={GITHUB_URL}
        latencyMs={connectionStatus === "connected" ? latencyMs : null}
        databaseName={databaseName}
      />

      <div className={styles.body}>
        {isNarrowViewport ? (
          <>
            <button
              type="button"
              className={styles.sidebarToggle}
              onClick={() => setDrawerOpen(true)}
              aria-haspopup="dialog"
            >
              <MenuIcon width={15} height={15} />
              Schema &amp; example questions
            </button>
            <Drawer
              open={drawerOpen}
              onClose={() => setDrawerOpen(false)}
              title="Schema & example questions"
            >
              {sidebarContent}
            </Drawer>
          </>
        ) : (
          <aside className={styles.sidebar}>{sidebarContent}</aside>
        )}

        <main className={styles.main} id="main-content" tabIndex={-1}>
          <QueryInput
            ref={questionInputRef}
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
