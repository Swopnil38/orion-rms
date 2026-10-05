import { render, screen, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import messages from "@/i18n/messages/en";
import type { CustomerDisplayState } from "@/lib/api/display";
import { SurfaceProvider, type Location } from "@/lib/surface";

import { DisplayScreen } from "./customer-display";

const money = (amount: number) => ({ amount, currency: "USD" });

const location = { id: "loc", name: "Demo Bistro", currency: "USD", locale: "en-US", timezone: "UTC" } as Location;

function state(extra: Partial<CustomerDisplayState> = {}): CustomerDisplayState {
  return {
    state: "order",
    server_time: "2026-10-05T12:00:00Z",
    check_id: "c1",
    number: 12,
    mode: "counter",
    version: 3,
    lines: [
      {
        id: "l1",
        name: "Bistro burger",
        quantity: 2,
        modifiers: ["Medium rare", "  No onions"],
        line_total: money(2400),
      },
      { id: "l2", name: "Soda", quantity: 1, modifiers: [], line_total: money(300) },
    ],
    subtotal: money(2700),
    discount_total: money(0),
    service_charge_total: money(0),
    tax_total: money(216),
    total: money(2916),
    paid_total: money(0),
    balance_due: money(2916),
    thanks_until: null,
    loyalty: null,
    loyalty_invite: false,
    ...extra,
  };
}

function renderDisplay(display: CustomerDisplayState) {
  return render(
    <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
      <SurfaceProvider value={{ location, permissions: ["display.view"], user: null }}>
        <DisplayScreen display={display} locationName="Demo Bistro" />
      </SurfaceProvider>
    </NextIntlClientProvider>,
  );
}

describe("CustomerDisplay (POS-11)", () => {
  it("shows a welcome while nothing is being rung up", () => {
    renderDisplay(state({ state: "idle", lines: [], number: null }));
    expect(screen.getByRole("heading", { level: 1, name: "Welcome to Demo Bistro" })).toBeInTheDocument();
  });

  it("shows the live lines, modifiers and total", () => {
    renderDisplay(state());
    expect(screen.getByRole("heading", { level: 1, name: "Your order" })).toBeInTheDocument();
    expect(screen.getByText("Order #12")).toBeInTheDocument();
    const lines = screen.getByRole("list", { name: "Items in your order" });
    expect(within(lines).getByText("Bistro burger")).toBeInTheDocument();
    expect(within(lines).getByText("2 ×")).toBeInTheDocument();
    expect(within(lines).getByText("Medium rare")).toBeInTheDocument();
    expect(within(lines).getByText("No onions")).toBeInTheDocument();
    expect(within(lines).getByText("$24.00")).toBeInTheDocument();
    expect(screen.getByText("Total")).toBeInTheDocument();
    expect(screen.getByText("$29.16")).toBeInTheDocument();
    expect(screen.getByText("Tax")).toBeInTheDocument();
  });

  it("hides discount and service lines when they are zero and shows them when they apply", () => {
    const { unmount } = renderDisplay(state());
    expect(screen.queryByText("Discounts")).not.toBeInTheDocument();
    expect(screen.queryByText("Service charge")).not.toBeInTheDocument();
    unmount();
    renderDisplay(state({ discount_total: money(300), service_charge_total: money(100) }));
    expect(screen.getByText("Discounts")).toBeInTheDocument();
    expect(screen.getByText("Service charge")).toBeInTheDocument();
  });

  it("shows paid so far and the balance for a part-paid order", () => {
    renderDisplay(state({ paid_total: money(1000), balance_due: money(1916) }));
    expect(screen.getByText("Paid so far")).toBeInTheDocument();
    expect(screen.getByText("Balance due")).toBeInTheDocument();
    expect(screen.getByText("$19.16")).toBeInTheDocument();
  });

  it("has no staff controls: nothing to press, type or follow", () => {
    renderDisplay(state());
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(screen.queryAllByRole("link")).toHaveLength(0);
    expect(screen.queryAllByRole("textbox")).toHaveLength(0);
  });

  it("thanks the customer, calls the number and invites a stranger to join loyalty", () => {
    renderDisplay(state({ state: "thanks", paid_total: money(2916), balance_due: money(0), loyalty_invite: true }));
    expect(screen.getByRole("heading", { level: 1, name: "Thank you!" })).toBeInTheDocument();
    expect(screen.getByText("We will call order number 12 when it is ready.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Join our loyalty program" })).toBeInTheDocument();
    expect(screen.queryByText(/You earned/)).not.toBeInTheDocument();
  });

  it("shows a loyalty guest their name, points earned and balance", () => {
    renderDisplay(
      state({
        state: "thanks",
        loyalty: { first_name: "Ada", points_earned: 29, balance: 129, tier: "Gold" },
        loyalty_invite: false,
      }),
    );
    expect(screen.getByRole("heading", { level: 1, name: "Thank you, Ada!" })).toBeInTheDocument();
    expect(screen.getByText("You earned 29 points today.")).toBeInTheDocument();
    expect(screen.getByText("Your balance is 129 points.")).toBeInTheDocument();
    expect(screen.getByText("Member tier: Gold")).toBeInTheDocument();
    expect(screen.queryByText("Join our loyalty program")).not.toBeInTheDocument();
  });

  it("does not claim points that have not posted yet", () => {
    renderDisplay(
      state({
        state: "thanks",
        loyalty: { first_name: "", points_earned: 0, balance: 100, tier: "" },
        loyalty_invite: false,
      }),
    );
    expect(screen.queryByText(/You earned/)).not.toBeInTheDocument();
    expect(screen.getByText("Your balance is 100 points.")).toBeInTheDocument();
  });

  it("does not call a number for a table order", () => {
    renderDisplay(state({ state: "thanks", mode: "table", number: 3 }));
    expect(screen.queryByText(/We will call order number/)).not.toBeInTheDocument();
  });
});
