import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { Catalog, Check } from "@/lib/api/orders";
import type { UpsellSuggestion } from "@/lib/api/sage";

import { UpsellStrip, usableSuggestions } from "./upsell-strip";

const state = vi.hoisted(() => ({
  online: true,
  data: undefined as { enabled: boolean; suggestions: unknown[] } | undefined,
  enabledArg: undefined as boolean | undefined,
}));
const accepted = vi.fn();

vi.mock("./pos-context", () => ({ usePos: () => ({ loc: "loc-1", online: state.online }) }));
vi.mock("@/lib/api/sage", () => ({
  useUpsell: (_loc: string, _ids: readonly string[], enabled: boolean) => {
    state.enabledArg = enabled;
    return { data: enabled ? state.data : undefined };
  },
  recordUpsellAccepted: (...args: unknown[]) => accepted(...args),
}));

const money = (amount: number) => ({ amount, currency: "USD" });
const item = (id: string, name: string, over: Record<string, unknown> = {}) =>
  ({ id, name, price: money(900), is_86d: false, modifier_group_ids: [], category_id: "c1", ...over }) as unknown;
const catalog = {
  items: [item("fries", "Fries"), item("shake", "Shake"), item("soup", "Soup", { is_86d: true })],
} as unknown as Catalog;
const check = {
  id: "chk-1",
  status: "open",
  items: [{ id: "l1", item_id: "burger", status: "sent" }],
} as unknown as Check;
const suggestion = (itemId: string, name: string): UpsellSuggestion => ({
  item_id: itemId,
  name,
  price: money(900),
  because_item_id: "burger",
  because_name: "Burger",
  checks_together: 12,
  confidence_bp: 4000,
  reason: "Ordered together on 12 checks",
});

beforeEach(() => {
  state.online = true;
  state.data = { enabled: true, suggestions: [suggestion("fries", "Fries"), suggestion("soup", "Soup")] };
  accepted.mockClear();
});

describe("usableSuggestions (POS-10)", () => {
  const items = (catalog as unknown as { items: Catalog["items"] }).items;

  it("drops 86'd and unknown items and keeps the server's order", () => {
    const shown = usableSuggestions(
      [
        suggestion("soup", "Soup"),
        suggestion("gone", "Gone"),
        suggestion("shake", "Shake"),
        suggestion("fries", "Fries"),
      ],
      items,
    );
    expect(shown.map((s) => s.item.name)).toEqual(["Shake", "Fries"]);
  });

  it("shows each item once and at most four", () => {
    const many = Array.from({ length: 6 }, (_, i) => item(`i${i}`, `Item ${i}`)) as Catalog["items"];
    const shown = usableSuggestions([...many.map((m) => suggestion(m.id, m.name)), suggestion("i0", "Item 0")], many);
    expect(shown).toHaveLength(4);
  });
});

describe("UpsellStrip (POS-10: one tap to add)", () => {
  it("offers a suggestion, adds it on tap and records the acceptance", () => {
    const onPick = vi.fn();
    renderWithSurface(<UpsellStrip check={check} catalog={catalog} onPick={onPick} />, ["orders.create"]);
    expect(screen.getByText("Goes well with")).toBeInTheDocument();
    expect(screen.queryByText("Soup")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add Fries, often ordered with Burger" }));
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ id: "fries" }));
    expect(accepted).toHaveBeenCalledWith("loc-1", { checkId: "chk-1", itemId: "burger", suggestedItemId: "fries" });
  });

  it("stays out of the way when switched off, empty or offline", () => {
    state.data = { enabled: false, suggestions: [suggestion("fries", "Fries")] };
    const off = renderWithSurface(<UpsellStrip check={check} catalog={catalog} onPick={() => {}} />);
    expect(screen.queryByText("Goes well with")).not.toBeInTheDocument();
    off.unmount();

    state.data = { enabled: true, suggestions: [] };
    const empty = renderWithSurface(<UpsellStrip check={check} catalog={catalog} onPick={() => {}} />);
    expect(screen.queryByText("Goes well with")).not.toBeInTheDocument();
    empty.unmount();

    state.data = { enabled: true, suggestions: [suggestion("fries", "Fries")] };
    state.online = false;
    renderWithSurface(<UpsellStrip check={check} catalog={catalog} onPick={() => {}} />);
    expect(state.enabledArg).toBe(false);
    expect(screen.queryByText("Goes well with")).not.toBeInTheDocument();
  });
});
