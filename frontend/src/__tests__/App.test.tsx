import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type { SchemaResponse } from "../api/types";

const SCHEMA: SchemaResponse = {
  dialect: "postgresql",
  tables: [
    {
      name: "assets",
      columns: [{ name: "id", type: "INTEGER", nullable: false, primary_key: true }],
      foreign_keys: [],
      primary_key_columns: ["id"],
    },
  ],
};

/** Stands in for window.matchMedia, so useMediaQuery (App's own hook for
 * deciding whether the schema/suggested-questions sidebar renders inline
 * or inside the mobile Drawer) reports whichever breakpoint state the
 * test needs, deterministically — no real viewport resize involved. */
function mockViewport(isNarrow: boolean) {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
        matches: isNarrow,
        media: query,
        onchange: null,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
        addListener: () => undefined,
        removeListener: () => undefined,
        dispatchEvent: () => false,
      }) as MediaQueryList,
  );
}

describe("App — responsive sidebar/drawer", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: () => Promise.resolve(SCHEMA),
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renders the schema sidebar inline, with no drawer toggle, on a wide viewport", async () => {
    mockViewport(false);
    render(<App />);

    await waitFor(() => expect(screen.getByText("assets")).toBeInTheDocument());

    expect(screen.queryByRole("button", { name: /schema & example questions/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("hides the sidebar behind a toggle button, not a dialog, on a narrow viewport until opened", async () => {
    mockViewport(true);
    render(<App />);

    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: /schema & example questions/i }),
      ).toBeInTheDocument(),
    );
    expect(screen.queryByText("assets")).not.toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("opens the drawer with the schema content on a narrow viewport when the toggle is clicked", async () => {
    mockViewport(true);
    const user = userEvent.setup();
    render(<App />);

    const toggle = await screen.findByRole("button", { name: /schema & example questions/i });
    await user.click(toggle);

    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("assets")).toBeInTheDocument();
  });

  it("has a skip link pointing at the main content region", async () => {
    mockViewport(false);
    render(<App />);
    await waitFor(() => expect(screen.getByText("assets")).toBeInTheDocument());

    const skipLink = screen.getByRole("link", { name: /skip to main content/i });
    expect(skipLink).toHaveAttribute("href", "#main-content");
  });
});
