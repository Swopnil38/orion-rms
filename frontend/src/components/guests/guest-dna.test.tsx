import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { GuestDna } from "@/lib/api/engagement";

import { GuestDnaCard } from "./guest-dna";

const state = vi.hoisted(() => ({ result: {} as Record<string, unknown> }));
vi.mock("@/lib/api/engagement", () => ({ useGuestDna: () => state.result }));

const money = (amount: number) => ({ amount, currency: "USD" });
const dna: GuestDna = {
  guest_id: "g1",
  visit_count: 9,
  no_show_count: 1,
  first_visit_at: "2026-01-10T18:00:00Z",
  last_visit_at: "2026-09-29T18:00:00Z",
  lifetime_spend: money(82_800),
  average_spend: money(9_200),
  average_days_between_visits: 10,
  visits_per_month: 3,
  allergies: [],
  tags: ["regular"],
  consent: { marketing: true },
  loyalty: { tier: "Silver", balance: 620, lifetime_points: 900 },
  preferences: {
    favorite_items: [{ name: "Burger", quantity: 7 }],
    preferred_server: "Sam",
    preferred_section: "Patio",
    preferred_location: "Downtown",
  },
  churn: { at_risk: false },
};
const ready = (data: GuestDna) => ({ isPending: false, isError: false, error: null, data, refetch: vi.fn() });

describe("Guest DNA card (GST-02)", () => {
  it("shows spend, rhythm, favorites, preferences and consent", () => {
    state.result = ready(dna);
    renderWithSurface(<GuestDnaCard guestId="g1" />, ["guests.view"]);
    expect(screen.getByRole("heading", { name: "Guest DNA" })).toBeInTheDocument();
    expect(screen.getByText("$828.00")).toBeInTheDocument();
    expect(screen.getByText("$92.00")).toBeInTheDocument();
    expect(screen.getByText("Every 10 days")).toBeInTheDocument();
    expect(screen.getByText("Burger ×7")).toBeInTheDocument();
    expect(screen.getByText("Sam")).toBeInTheDocument();
    expect(screen.getByText("Patio")).toBeInTheDocument();
    expect(screen.getByText("Agreed to marketing")).toBeInTheDocument();
    expect(screen.getByText("Silver member")).toBeInTheDocument();
    expect(screen.queryByText("Hasn't been back")).not.toBeInTheDocument();
  });

  it("flags a guest who has gone quiet and says no consent plainly", () => {
    state.result = ready({
      ...dna,
      consent: { marketing: false },
      preferences: null,
      loyalty: null,
      churn: { at_risk: true, days_since_last_visit: 70, usual_days_between_visits: 14 },
    });
    renderWithSurface(<GuestDnaCard guestId="g1" />, ["guests.view"]);
    expect(screen.getByText("Hasn't been back")).toBeInTheDocument();
    expect(screen.getByText(/Last here 70 days ago, usually every 14 days/)).toBeInTheDocument();
    expect(screen.getByText("No marketing consent")).toBeInTheDocument();
    expect(screen.getByText(/No favorites yet/)).toBeInTheDocument();
  });

  it("shows a loading state and a retryable error", () => {
    state.result = { isPending: true, isError: false, error: null, data: undefined, refetch: vi.fn() };
    const first = renderWithSurface(<GuestDnaCard guestId="g1" />);
    expect(screen.getByRole("status")).toBeInTheDocument();
    first.unmount();
    const refetch = vi.fn();
    state.result = { isPending: false, isError: true, error: new Error("x"), data: undefined, refetch };
    renderWithSurface(<GuestDnaCard guestId="g1" />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});
