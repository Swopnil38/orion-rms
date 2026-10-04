import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { DensityProvider } from "@/lib/density";

import { Button } from "./button";

describe("Button", () => {
  it("is disabled and busy while loading so it cannot double-submit", async () => {
    const onClick = vi.fn();
    render(
      <Button loading onClick={onClick}>
        Pay
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Pay" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
    await userEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("defaults to the large size on touch surfaces", () => {
    render(
      <DensityProvider value="touch">
        <Button>Send</Button>
      </DensityProvider>,
    );
    expect(screen.getByRole("button", { name: "Send" }).className).toContain("h-14");
  });

  it("defaults to type=button so it never submits forms by accident", () => {
    render(<Button>Open</Button>);
    expect(screen.getByRole("button")).toHaveAttribute("type", "button");
  });
});
