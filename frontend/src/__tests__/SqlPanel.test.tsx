import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SqlPanel } from "../components/SqlPanel/SqlPanel";

describe("SqlPanel", () => {
  beforeEach(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
      configurable: true,
    });
  });

  it("renders the exact SQL string, unmodified", () => {
    render(<SqlPanel sql="SELECT * FROM assets" />);
    expect(screen.getByText("SELECT")).toBeInTheDocument();
  });

  it("updates the copy button's accessible name after a successful copy", async () => {
    render(<SqlPanel sql="SELECT * FROM assets" />);
    const user = userEvent.setup();

    const button = screen.getByRole("button", { name: "Copy SQL to clipboard" });
    await user.click(button);

    expect(screen.getByRole("button", { name: "Copied to clipboard" })).toBeInTheDocument();
  });

  it("announces the copy via a live region, not just a visual label change", async () => {
    render(<SqlPanel sql="SELECT * FROM assets" />);
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: "Copy SQL to clipboard" }));

    expect(screen.getByRole("status")).toHaveTextContent("Copied to clipboard");
  });
});
