import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { PinPad } from "./pin-pad";

const labels = {
  pad: "PIN pad",
  digit: (d: string) => `Digit ${d}`,
  clear: "Clear",
  backspace: "Delete last digit",
  entered: (c: number, l: number) => `${c} of ${l} digits entered`,
};

describe("PinPad", () => {
  it("masks digits and auto-submits on the final digit", async () => {
    const onSubmit = vi.fn();
    render(<PinPad onSubmit={onSubmit} labels={labels} />);
    for (const d of ["1", "2", "3"]) await userEvent.click(screen.getByLabelText(`Digit ${d}`));
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveAccessibleName("3 of 4 digits entered");
    // Entered digits are only shown as filled dots, never as text.
    expect(document.querySelectorAll('[data-filled="true"]')).toHaveLength(3);
    expect(screen.getByRole("status").textContent).toBe("");
    await userEvent.click(screen.getByLabelText("Digit 4"));
    expect(onSubmit).toHaveBeenCalledWith("1234");
  });

  it("supports backspace and the physical keyboard", async () => {
    const onSubmit = vi.fn();
    render(<PinPad onSubmit={onSubmit} labels={labels} />);
    await userEvent.keyboard("12");
    await userEvent.click(screen.getByLabelText("Delete last digit"));
    await userEvent.keyboard("345");
    expect(onSubmit).toHaveBeenCalledWith("1345");
  });

  it("clears the entry and shows the message after a failure", async () => {
    function Harness() {
      const [error, setError] = useState<string | null>(null);
      return <PinPad onSubmit={() => setError("Wrong PIN. Try again.")} error={error} labels={labels} />;
    }
    render(<Harness />);
    await userEvent.keyboard("9999");
    expect(screen.getByRole("alert")).toHaveTextContent("Wrong PIN. Try again.");
    expect(screen.getByRole("status")).toHaveAccessibleName("0 of 4 digits entered");
  });
});
