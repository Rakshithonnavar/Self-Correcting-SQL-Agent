import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { QueryInput } from "../components/QueryInput/QueryInput";

/** A thin controlled-component harness: QueryInput owns no state itself
 * (App.tsx does), so these tests exercise it the same way App does. */
function ControlledQueryInput({
  loading = false,
  onSubmit,
}: {
  loading?: boolean;
  onSubmit: (question: string) => void;
}) {
  const [value, setValue] = useState("");
  return <QueryInput value={value} onChange={setValue} onSubmit={onSubmit} loading={loading} />;
}

describe("QueryInput", () => {
  it("submits the current value when Enter is pressed without Shift", async () => {
    const onSubmit = vi.fn();
    render(<ControlledQueryInput onSubmit={onSubmit} />);
    const textarea = screen.getByLabelText(/ask a question/i);
    await userEvent.type(textarea, "How many assets are there?");
    await userEvent.keyboard("{Enter}");
    expect(onSubmit).toHaveBeenCalledWith("How many assets are there?");
  });

  it("does not submit when Shift+Enter is pressed (inserts a newline instead)", async () => {
    const onSubmit = vi.fn();
    render(<ControlledQueryInput onSubmit={onSubmit} />);
    const textarea = screen.getByLabelText(/ask a question/i);
    await userEvent.type(textarea, "line one");
    await userEvent.keyboard("{Shift>}{Enter}{/Shift}");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("disables the Ask button when the input is empty", () => {
    render(<ControlledQueryInput onSubmit={vi.fn()} />);
    expect(screen.getByRole("button", { name: /ask/i })).toBeDisabled();
  });

  it("disables the textarea and button while loading", () => {
    render(<ControlledQueryInput onSubmit={vi.fn()} loading />);
    expect(screen.getByLabelText(/ask a question/i)).toBeDisabled();
    expect(screen.getByRole("button", { name: /asking/i })).toBeDisabled();
  });

  it("caps the question at the configured max length", () => {
    render(<ControlledQueryInput onSubmit={vi.fn()} />);
    const textarea = screen.getByLabelText(/ask a question/i) as HTMLTextAreaElement;
    expect(textarea.maxLength).toBe(500);
  });
});
