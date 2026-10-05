import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import messages from "@/i18n/messages/en";
import type { CounterOrder } from "@/lib/kds/counter-orders";
import { SurfaceProvider, type Location } from "@/lib/surface";

const collect = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/kitchen", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/kitchen")>()),
  kitchenActions: { collect },
}));

const board = vi.hoisted(() => ({
  current: {
    preparing: [] as CounterOrder[],
    ready: [] as CounterOrder[],
    isPending: false,
    isError: false,
    isFetching: false,
    refetch: vi.fn(),
    clockOffsetMs: 0,
  },
}));
vi.mock("@/lib/api/counter-orders", () => ({ useCounterOrders: () => board.current }));

import { CounterCall } from "./counter-call";

const location = { id: "loc", name: "Demo Bistro", currency: "USD", locale: "en-US", timezone: "UTC" } as Location;

const order = (n: number, extra: Partial<CounterOrder> = {}): CounterOrder => ({
  check_id: `check-${n}`,
  number: n,
  fired_at: new Date(Date.now() - 300_000).toISOString(),
  ready_at: new Date(Date.now() - 65_000).toISOString(),
  items: [
    { name: "Fries", quantity: 2 },
    { name: "Soda", quantity: 1 },
  ],
  ...extra,
});

function renderCall(permissions: string[] = ["kitchen.view", "kitchen.bump"]) {
  return render(
    <NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">
      <SurfaceProvider value={{ location, permissions, user: null }}>
        <CounterCall locationId="loc" />
      </SurfaceProvider>
    </NextIntlClientProvider>,
  );
}

describe("CounterCall (expo call the number, J-02)", () => {
  beforeEach(() => {
    collect.mockReset();
    board.current = { ...board.current, preparing: [], ready: [], isPending: false, isError: false };
  });

  it("lists ready orders large with their items and how long they have waited", () => {
    board.current.ready = [order(12), order(14)];
    renderCall();
    const first = screen.getByRole("article", { name: "Order 12" });
    expect(within(first).getByTestId("counter-ready-number")).toHaveTextContent("#12");
    expect(within(first).getByText("2× Fries, Soda")).toBeInTheDocument();
    expect(within(first).getByText(/Ready for 1:0\d/)).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Order 14" })).toBeInTheDocument();
    expect(screen.getByTestId("counter-ready-count")).toHaveTextContent("2 ready");
  });

  it("marks an order collected through the outbox with its check id", async () => {
    board.current.ready = [order(12)];
    renderCall();
    await userEvent.click(screen.getByRole("button", { name: "Mark order 12 collected" }));
    expect(collect).toHaveBeenCalledWith("loc", "check-12", "Collect order 12");
  });

  it("shows orders still cooking beside the ready ones", () => {
    board.current.preparing = [order(15, { ready_at: null })];
    renderCall();
    const section = screen.getByRole("region", { name: /Preparing/ });
    expect(within(section).getByText("#15")).toBeInTheDocument();
    expect(within(section).getByText("3 items")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "No orders ready" })).toBeInTheDocument();
  });

  it("says so when nothing is waiting at all", () => {
    renderCall();
    expect(screen.getByRole("heading", { name: "No orders ready" })).toBeInTheDocument();
    expect(screen.getByText("Nothing in the kitchen for the counter.")).toBeInTheDocument();
  });

  it("offers no collect button to a screen that may not bump", () => {
    board.current.ready = [order(12)];
    renderCall(["kitchen.view"]);
    expect(screen.getByRole("article", { name: "Order 12" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /collected/ })).not.toBeInTheDocument();
  });

  it("shows a retry when the list cannot load", async () => {
    board.current.isError = true;
    renderCall();
    expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load the counter orders.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(board.current.refetch).toHaveBeenCalled();
  });
});
