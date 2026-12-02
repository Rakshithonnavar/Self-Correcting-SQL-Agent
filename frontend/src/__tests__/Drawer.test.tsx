import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Drawer } from "../components/Drawer/Drawer";

describe("Drawer", () => {
  it("renders nothing when closed", () => {
    render(
      <Drawer open={false} onClose={vi.fn()} title="Schema">
        <p>content</p>
      </Drawer>,
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("renders as a labeled dialog with its children when open", () => {
    render(
      <Drawer open={true} onClose={vi.fn()} title="Schema & example questions">
        <p>panel content</p>
      </Drawer>,
    );
    const dialog = screen.getByRole("dialog", { name: "Schema & example questions" });
    expect(dialog).toBeInTheDocument();
    expect(screen.getByText("panel content")).toBeInTheDocument();
  });

  it("moves focus into the panel when it opens", () => {
    render(
      <Drawer open={true} onClose={vi.fn()} title="Schema">
        <button type="button">first action</button>
      </Drawer>,
    );
    expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();
  });

  it("calls onClose when the backdrop is clicked", async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    const { container } = render(
      <Drawer open={true} onClose={onClose} title="Schema">
        <p>content</p>
      </Drawer>,
    );
    const backdrop = container.querySelector("[aria-hidden='true']");
    expect(backdrop).not.toBeNull();
    await user.click(backdrop as Element);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("calls onClose when Escape is pressed", async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    render(
      <Drawer open={true} onClose={onClose} title="Schema">
        <p>content</p>
      </Drawer>,
    );
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("traps Tab within the panel's focusable elements", async () => {
    const user = userEvent.setup();
    render(
      <Drawer open={true} onClose={vi.fn()} title="Schema">
        <button type="button">only action</button>
      </Drawer>,
    );
    const closeButton = screen.getByRole("button", { name: "Close" });
    const onlyAction = screen.getByRole("button", { name: "only action" });

    expect(closeButton).toHaveFocus();
    await user.tab();
    expect(onlyAction).toHaveFocus();
    await user.tab(); // wraps back to the first focusable element
    expect(closeButton).toHaveFocus();
  });

  it("restores focus to the trigger that opened it, once it closes", async () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return (
        <div>
          <button type="button" onClick={() => setOpen(true)}>
            trigger
          </button>
          <Drawer open={open} onClose={() => setOpen(false)} title="Schema">
            <p>content</p>
          </Drawer>
        </div>
      );
    }
    const user = userEvent.setup();
    render(<Harness />);

    const trigger = screen.getByRole("button", { name: "trigger" });
    await user.click(trigger);

    const closeButton = screen.getByRole("button", { name: "Close" });
    expect(closeButton).toHaveFocus();

    await user.click(closeButton);
    expect(trigger).toHaveFocus();
  });

  it("locks body scroll while open and restores it on close", () => {
    const { rerender } = render(
      <Drawer open={true} onClose={vi.fn()} title="Schema">
        <p>content</p>
      </Drawer>,
    );
    expect(document.body.style.overflow).toBe("hidden");

    rerender(
      <Drawer open={false} onClose={vi.fn()} title="Schema">
        <p>content</p>
      </Drawer>,
    );
    expect(document.body.style.overflow).not.toBe("hidden");
  });
});
