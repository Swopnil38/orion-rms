import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { DeliveryOrder } from "@/lib/api/partners";

import { OrdersPanel } from "./orders-panel";

function order(over: Partial<DeliveryOrder>): DeliveryOrder {
  return {
    id: "o1",
    connection_id: "c1",
    provider: "ubereats",
    external_id: "ext-1",
    display_id: "A1",
    status: "pending_accept",
    customer_name: "Sam",
    provider_total: { amount: 2150, currency: "USD" },
    check_id: null,
    check_number: 0,
    check_total: { amount: 0, currency: "USD" },
    problem: "",
    lines: [{ external_id: "ext-burger", name: "Burger", quantity: 2, notes: "", modifiers: [] }],
    created_at: "2026-01-05T18:00:00Z",
    accepted_at: null,
    ...over,
  };
}

let orders: DeliveryOrder[] = [];
const mutate = vi.fn();

vi.mock("@/lib/api/partners", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/partners")>()),
  useDeliveryOrders: () => ({ isPending: false, isError: false, error: null, data: orders, refetch: vi.fn() }),
  useDeliveryOrderAction: () => ({ mutate, isPending: false, variables: undefined }),
}));

const OPERATE = ["partners.view", "partners.operate"];

describe("OrdersPanel", () => {
  beforeEach(() => {
    orders = [];
    mutate.mockReset();
  });

  it("lists orders that need a decision first, with their items and a note that ORION prices the check", () => {
    orders = [order({}), order({ id: "o2", display_id: "B2", status: "accepted" })];
    renderWithSurface(<OrdersPanel locationId="loc-1" />, OPERATE);
    const table = screen.getByRole("table", { name: "Delivery orders" });
    expect(within(table).getAllByRole("row")).toHaveLength(2); // header + the one waiting order
    expect(within(table).getByText("Waiting for you")).toBeInTheDocument();
    expect(within(table).getByText("2 × Burger")).toBeInTheDocument();
    expect(within(table).getByText("Provider says $21.50")).toBeInTheDocument();
  });

  it("accepts an order in one click", () => {
    orders = [order({})];
    renderWithSurface(<OrdersPanel locationId="loc-1" />, OPERATE);
    fireEvent.click(screen.getByRole("button", { name: /Accept/ }));
    expect(mutate).toHaveBeenCalledWith({ id: "o1", action: "accept", reason: "" }, expect.any(Object));
  });

  it("asks before rejecting and sends the reason", () => {
    orders = [order({})];
    renderWithSurface(<OrdersPanel locationId="loc-1" />, OPERATE);
    fireEvent.click(screen.getByRole("button", { name: /Reject/ }));
    expect(mutate).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Reason (optional)"), { target: { value: "  Kitchen is closed " } });
    fireEvent.click(screen.getByRole("button", { name: "Reject order" }));
    expect(mutate).toHaveBeenCalledWith(
      { id: "o1", action: "reject", reason: "Kitchen is closed" },
      expect.any(Object),
    );
  });

  it("cannot accept an order with unmatched items but can match them or reject it", () => {
    orders = [order({ status: "needs_mapping", problem: "Cola is not matched" })];
    renderWithSurface(<OrdersPanel locationId="loc-1" />, OPERATE);
    expect(screen.queryByRole("button", { name: /Accept/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Match items first" })).toHaveAttribute(
      "href",
      "/m/loc-1/integrations/delivery",
    );
    expect(screen.getByText("Cola is not matched")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Reject/ })).toBeInTheDocument();
  });

  it("offers a retry for an order that could not be sent to the kitchen", () => {
    orders = [order({ status: "failed", problem: "Kitchen printer is down" })];
    renderWithSurface(<OrdersPanel locationId="loc-1" />, OPERATE);
    expect(screen.getByText("Could not be sent to the kitchen")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Accept/ })).toBeInTheDocument();
  });

  it("moves an accepted order on to ready and picked up, and never offers to reject it", () => {
    orders = [
      order({ status: "accepted", check_id: "chk1", check_number: 41, check_total: { amount: 2300, currency: "USD" } }),
    ];
    renderWithSurface(<OrdersPanel locationId="loc-1" />, OPERATE);
    fireEvent.change(screen.getByLabelText("Show"), { target: { value: "active" } });
    expect(screen.getByText("$23.00")).toBeInTheDocument();
    expect(screen.getByText("Check 41")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Reject/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Ready for pickup/ }));
    expect(mutate).toHaveBeenCalledWith({ id: "o1", action: "ready", reason: "" }, expect.any(Object));
  });

  it("is read-only without the operate permission", () => {
    orders = [order({})];
    renderWithSurface(<OrdersPanel locationId="loc-1" />, ["partners.view"]);
    expect(screen.getByText("Waiting for you")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Accept|Reject/ })).not.toBeInTheDocument();
  });

  it("shows an empty state when nothing needs a decision", () => {
    orders = [order({ status: "completed" })];
    renderWithSurface(<OrdersPanel locationId="loc-1" />, OPERATE);
    expect(screen.getByText("No orders here")).toBeInTheDocument();
  });
});
