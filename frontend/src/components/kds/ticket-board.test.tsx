import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import { useToastStore } from "@/components/ui/toast";
import type { Station } from "@/lib/api/kitchen";
import { makeItem, makeTicket } from "@/lib/kds/test-fixtures";

const actions = vi.hoisted(() => ({
  start: vi.fn(),
  bumpTicket: vi.fn(),
  bumpItem: vi.fn(),
  acknowledgeAllergy: vi.fn(),
  recall: vi.fn(),
}));
vi.mock("@/lib/api/kitchen", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/kitchen")>()),
  kitchenActions: actions,
}));

import { TicketBoard } from "./ticket-board";

const station: Station = {
  id: "grill",
  name: "Grill",
  routes: ["grill"],
  is_expo: false,
  sort_order: 1,
  amber_after: 300,
  orange_after: 600,
  red_after: 900,
};

function renderBoard(tickets = [makeTicket()], overrides: Partial<Station> = {}, permissions: string[] = []) {
  const announce = vi.fn();
  renderWithSurface(
    <TicketBoard
      locationId="loc"
      station={{ ...station, ...overrides }}
      tickets={tickets}
      clockOffsetMs={0}
      announce={announce}
    />,
    permissions,
  );
  return { announce };
}

describe("TicketBoard", () => {
  beforeEach(() => {
    Object.values(actions).forEach((fn) => fn.mockReset());
    useToastStore.setState({ toasts: [] });
  });
  afterEach(() => vi.useRealTimers());

  it("KDS-02: shows table, server, seat, modifiers, notes and course", () => {
    renderBoard([
      makeTicket({
        table_label: "12",
        server_name: "Sofia",
        items: [
          makeItem({
            name: "Ribeye steak",
            quantity: 2,
            seat: 3,
            modifiers: ["Medium rare", "No onions"],
            notes: "Sauce on the side",
          }),
        ],
      }),
    ]);
    const ticket = screen.getByRole("article", { name: "Table 12" });
    expect(within(ticket).getByText("Sofia")).toBeInTheDocument();
    expect(within(ticket).getByText("Ribeye steak")).toBeInTheDocument();
    expect(within(ticket).getByText("2×")).toBeInTheDocument();
    expect(within(ticket).getByRole("button", { name: "Bump 2× Ribeye steak, seat 3" })).toBeInTheDocument();
    expect(within(ticket).getByText("S3")).toBeInTheDocument();
    expect(within(ticket).getByText("Medium rare")).toHaveClass("text-muted");
    expect(within(ticket).getByText("No onions")).toHaveClass("text-warning");
    expect(within(ticket).getByText("Note: Sauce on the side")).toBeInTheDocument();
    expect(within(ticket).getByRole("heading", { name: "Mains" })).toBeInTheDocument();
  });

  it("POS-07: Print chit shows only with print.use", () => {
    renderBoard();
    expect(screen.queryByRole("button", { name: "Print chit" })).toBeNull();
  });

  it("POS-07: Print chit is offered on a ticket for staff with print.use", () => {
    renderBoard([makeTicket()], {}, ["print.use"]);
    expect(screen.getByRole("button", { name: "Print chit" })).toBeInTheDocument();
  });

  it("KDS-02: counter orders show the order number", () => {
    renderBoard([makeTicket({ table_label: "", check_number: 7, mode: "counter" })]);
    expect(screen.getByRole("article", { name: "Order #7" })).toBeInTheDocument();
  });

  it("KDS-03: re-colours the ticket locally every second with a text label", () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    const fired = new Date("2026-10-04T18:00:00Z");
    vi.setSystemTime(new Date(fired.getTime() + 299_000));
    renderBoard([makeTicket({ fired_at: fired.toISOString() })]);
    const ticket = screen.getByTestId("kds-ticket");
    expect(ticket).toHaveAttribute("data-aging", "fresh");
    expect(within(ticket).getByText("On time")).toBeInTheDocument();
    expect(within(ticket).getByText("4:59")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(1000));
    expect(ticket).toHaveAttribute("data-aging", "aging");
    expect(within(ticket).getByText("Aging")).toBeInTheDocument();
    expect(within(ticket).getByText("5:00")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(600_000));
    expect(ticket).toHaveAttribute("data-aging", "overdue");
    expect(within(ticket).getByText("Overdue")).toBeInTheDocument();
  });

  it("KDS-04: an allergy item shows the red band and cannot be bumped until acknowledged", async () => {
    const allergic = makeItem({ name: "Caesar salad", allergy: "Peanuts" });
    const ticket = makeTicket({ items: [allergic] });
    const { announce } = renderBoard([ticket]);
    const user = userEvent.setup();

    await user.click(screen.getByRole("button", { name: "Bump ticket Table 12" }));
    expect(actions.bumpTicket).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Bump 1× Caesar salad, seat 1" }));
    expect(actions.bumpItem).not.toHaveBeenCalled();
    expect(useToastStore.getState().toasts.at(-1)?.title).toBe("Acknowledge the allergy on Caesar salad first.");
    expect(announce).toHaveBeenCalledWith("Acknowledge the allergy on Caesar salad first.", true);

    await user.click(screen.getByRole("button", { name: /Allergy: Peanuts/ }));
    expect(actions.acknowledgeAllergy).toHaveBeenCalledWith(
      "loc",
      allergic.id,
      expect.stringContaining("Caesar salad"),
    );
  });

  it("KDS-04: once acknowledged the band stays, and the item can be bumped", async () => {
    const acked = makeItem({ name: "Caesar salad", allergy: "Peanuts", allergy_acknowledged: true });
    renderBoard([makeTicket({ items: [acked] })]);
    expect(screen.getByText("Allergy: Peanuts")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Allergy: Peanuts/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Bump 1× Caesar salad, seat 1" }));
    expect(actions.bumpItem).toHaveBeenCalledWith("loc", acked.id, expect.any(String));
  });

  it("KDS-05: the ticket header bumps the whole ticket; start is offered on new tickets", async () => {
    const ticket = makeTicket();
    const { announce } = renderBoard([ticket]);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Start Table 12" }));
    expect(actions.start).toHaveBeenCalledWith("loc", ticket.id, "Start Table 12");
    await user.click(screen.getByRole("button", { name: "Bump ticket Table 12" }));
    expect(actions.bumpTicket).toHaveBeenCalledWith("loc", ticket.id, "Bump Table 12");
    expect(announce).toHaveBeenCalledWith("Table 12 bumped.");
  });

  it("done and voided items are not bumpable", () => {
    renderBoard([
      makeTicket({
        status: "in_progress",
        items: [makeItem({ name: "Fries", status: "done" }), makeItem({ name: "Soup", status: "voided" })],
      }),
    ]);
    expect(screen.getByRole("button", { name: /Fries/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Soup/ })).toBeDisabled();
    expect(screen.getByText("Void — do not make")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Start/ })).toBeNull();
  });

  it("expo shows which items stations have made", () => {
    renderBoard([makeTicket({ items: [makeItem({ name: "Fries", ready: true }), makeItem({ name: "Burger" })] })], {
      is_expo: true,
    });
    expect(screen.getByText("1 of 2 ready")).toBeInTheDocument();
    expect(screen.getByText("Ready")).toBeInTheDocument();
  });

  it("shows an empty state with no open tickets", () => {
    renderBoard([]);
    expect(screen.getByRole("heading", { name: "No open tickets" })).toBeInTheDocument();
  });
});
