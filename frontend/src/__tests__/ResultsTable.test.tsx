import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ResultsTable } from "../components/ResultsTable/ResultsTable";

const columns = ["name", "severity"];
const rows = [
  { name: "billing-worker", severity: "critical" },
  { name: "auth-service", severity: "high" },
  { name: "payments-api", severity: "critical" },
];

describe("ResultsTable", () => {
  it("renders every row and column", () => {
    render(
      <ResultsTable question="q" columns={columns} rows={rows} rowCount={3} truncated={false} />,
    );
    expect(screen.getByText("billing-worker")).toBeInTheDocument();
    expect(screen.getByText("auth-service")).toBeInTheDocument();
    expect(screen.getByText("payments-api")).toBeInTheDocument();
  });

  it("shows the truncated badge only when truncated is true", () => {
    const { rerender } = render(
      <ResultsTable question="q" columns={columns} rows={rows} rowCount={3} truncated={false} />,
    );
    expect(screen.queryByText("TRUNCATED")).not.toBeInTheDocument();

    rerender(
      <ResultsTable question="q" columns={columns} rows={rows} rowCount={3} truncated={true} />,
    );
    expect(screen.getByText("TRUNCATED")).toBeInTheDocument();
  });

  it("renders NULL for a null or undefined cell value", () => {
    render(
      <ResultsTable
        question="q"
        columns={["name", "note"]}
        rows={[{ name: "a", note: null }]}
        rowCount={1}
        truncated={false}
      />,
    );
    expect(screen.getByText("NULL")).toBeInTheDocument();
  });

  it("sorts rows ascending, then descending, then back to original order on repeated clicks", async () => {
    render(
      <ResultsTable question="q" columns={columns} rows={rows} rowCount={3} truncated={false} />,
    );
    const user = userEvent.setup();
    const sortButton = screen.getByRole("button", { name: /sort by name/i });

    await user.click(sortButton); // ascending
    let cells = screen.getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell")[0]!.textContent);
    expect(cells).toEqual(["auth-service", "billing-worker", "payments-api"]);

    await user.click(sortButton); // descending
    cells = screen.getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell")[0]!.textContent);
    expect(cells).toEqual(["payments-api", "billing-worker", "auth-service"]);

    await user.click(sortButton); // back to original order
    cells = screen.getAllByRole("row").slice(1).map((row) => within(row).getAllByRole("cell")[0]!.textContent);
    expect(cells).toEqual(["billing-worker", "auth-service", "payments-api"]);
  });

  it("reports sort state via aria-sort on the column header, for screen readers", async () => {
    render(
      <ResultsTable question="q" columns={columns} rows={rows} rowCount={3} truncated={false} />,
    );
    const user = userEvent.setup();
    const sortButton = screen.getByRole("button", { name: /sort by name/i });
    const severityButton = screen.getByRole("button", { name: /sort by severity/i });
    const nameHeader = sortButton.closest("th");
    const severityHeader = severityButton.closest("th");
    if (!nameHeader || !severityHeader) throw new Error("expected <th> ancestors");

    expect(nameHeader).toHaveAttribute("aria-sort", "none");

    await user.click(sortButton); // ascending
    expect(nameHeader).toHaveAttribute("aria-sort", "ascending");
    expect(severityHeader).toHaveAttribute("aria-sort", "none");

    await user.click(sortButton); // descending
    expect(nameHeader).toHaveAttribute("aria-sort", "descending");

    await user.click(sortButton); // back to unsorted
    expect(nameHeader).toHaveAttribute("aria-sort", "none");
  });

  it("shows an empty-state message and disables export when there are no rows", () => {
    render(<ResultsTable question="q" columns={columns} rows={[]} rowCount={0} truncated={false} />);
    expect(screen.getByText(/no rows returned/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /export csv/i })).toBeDisabled();
  });

  it("uses singular 'row' for a row count of exactly one", () => {
    render(
      <ResultsTable
        question="q"
        columns={["name"]}
        rows={[{ name: "a" }]}
        rowCount={1}
        truncated={false}
      />,
    );
    expect(screen.getByText("1 row")).toBeInTheDocument();
  });
});
