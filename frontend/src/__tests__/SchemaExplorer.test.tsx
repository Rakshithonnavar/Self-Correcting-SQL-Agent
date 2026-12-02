import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { TableSchema } from "../api/types";
import { SchemaExplorer } from "../components/SchemaExplorer/SchemaExplorer";

const tables: TableSchema[] = [
  {
    name: "assets",
    columns: [
      { name: "id", type: "INTEGER", nullable: false, primary_key: true },
      { name: "name", type: "TEXT", nullable: false, primary_key: false },
      { name: "owner_id", type: "INTEGER", nullable: true, primary_key: false },
    ],
    foreign_keys: [{ column: "owner_id", references_table: "users", references_column: "id" }],
    primary_key_columns: ["id"],
  },
];

describe("SchemaExplorer", () => {
  it("gives the primary-key badge an accessible label, not just a hover tooltip", async () => {
    render(<SchemaExplorer tables={tables} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /assets/i }));

    expect(screen.getByLabelText("Primary key")).toBeInTheDocument();
  });

  it("gives the foreign-key badge an accessible label naming what it references", async () => {
    render(<SchemaExplorer tables={tables} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /assets/i }));

    expect(screen.getByLabelText("Foreign key, references users.id")).toBeInTheDocument();
  });

  it("makes the key badges reachable by keyboard, not just mouse hover", async () => {
    render(<SchemaExplorer tables={tables} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /assets/i }));

    const pkBadge = screen.getByLabelText("Primary key");
    expect(pkBadge).toHaveAttribute("tabIndex", "0");
  });
});
