import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ExecutionTrace } from "../components/ExecutionTrace/ExecutionTrace";
import type { ExecutionTrace as ExecutionTraceData } from "../api/types";

describe("ExecutionTrace", () => {
  it("renders every pre-loop stage with its real measured duration", () => {
    const trace: ExecutionTraceData = {
      stages: [
        { name: "schema_introspection", duration_ms: 3.2, cached: false },
        { name: "table_selection", duration_ms: 0.8, cached: false },
        { name: "sample_value_population", duration_ms: 12.5, cached: false },
      ],
      attempts: [{ attempt_number: 1, stage: "success", duration_ms: 410, error: null }],
      total_duration_ms: 426.5,
    };
    render(<ExecutionTrace trace={trace} />);

    expect(screen.getByText("Schema introspection")).toBeInTheDocument();
    expect(screen.getByText("Table selection")).toBeInTheDocument();
    expect(screen.getByText("Sample-value sampling")).toBeInTheDocument();
    expect(screen.getByText("3 ms")).toBeInTheDocument();
    expect(screen.getByText("427 ms total")).toBeInTheDocument();
  });

  it("labels a successful attempt as Succeeded and shows no error text", () => {
    const trace: ExecutionTraceData = {
      stages: [],
      attempts: [{ attempt_number: 1, stage: "success", duration_ms: 200, error: null }],
      total_duration_ms: 200,
    };
    render(<ExecutionTrace trace={trace} />);

    expect(screen.getByText(/Attempt 1/)).toHaveTextContent("Attempt 1 · Succeeded");
  });

  it("renders a failed attempt's real stage label and the exact error message", () => {
    const trace: ExecutionTraceData = {
      stages: [],
      attempts: [
        {
          attempt_number: 1,
          stage: "validation",
          duration_ms: 1.1,
          error: "Table 'asets' is not in the connected database's schema.",
        },
        { attempt_number: 2, stage: "success", duration_ms: 300, error: null },
      ],
      total_duration_ms: 301.1,
    };
    render(<ExecutionTrace trace={trace} />);

    expect(screen.getByText(/Attempt 1/)).toHaveTextContent(
      "Attempt 1 · Rejected by a safety guardrail",
    );
    expect(
      screen.getByText("Table 'asets' is not in the connected database's schema."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Attempt 2/)).toHaveTextContent("Attempt 2 · Succeeded");
  });

  it("labels a timed-out attempt distinctly from a validation or execution failure", () => {
    const trace: ExecutionTraceData = {
      stages: [],
      attempts: [
        { attempt_number: 1, stage: "timeout", duration_ms: 10000, error: "Query did not complete" },
      ],
      total_duration_ms: 10000,
    };
    render(<ExecutionTrace trace={trace} />);

    expect(screen.getByText(/Attempt 1/)).toHaveTextContent("Attempt 1 · Query timed out");
  });

  it("renders an unrecognized stage name as-is rather than hiding it", () => {
    const trace: ExecutionTraceData = {
      stages: [{ name: "some_future_stage", duration_ms: 1, cached: false }],
      attempts: [],
      total_duration_ms: 1,
    };
    render(<ExecutionTrace trace={trace} />);

    expect(screen.getByText("some_future_stage")).toBeInTheDocument();
  });

  it("shows a cache-hit badge only on a stage the backend actually served from cache", () => {
    const trace: ExecutionTraceData = {
      stages: [
        { name: "schema_introspection", duration_ms: 0.4, cached: true },
        { name: "table_selection", duration_ms: 0.1, cached: false },
      ],
      attempts: [],
      total_duration_ms: 0.5,
    };
    render(<ExecutionTrace trace={trace} />);

    expect(screen.getByText("Schema introspection")).toHaveTextContent("cache hit");
    expect(screen.getByText("Table selection")).not.toHaveTextContent("cache hit");
  });
});
