import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { NoShowRisk, Recommendation } from "@/lib/api/intelligence";

import { AlertCard } from "./alert-card";
import { NoShowRiskBadge, WaitEtaLine } from "./host-hooks";

const mutate = vi.fn();
vi.mock("@/lib/api/intelligence", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/intelligence")>()),
  useAlertAction: () => ({ mutate, isPending: false, error: null, reset: vi.fn() }),
}));

const rec = (over: Partial<Recommendation>): Recommendation => ({
  id: "r1",
  domain: "vault",
  kind: "vault.void_rate",
  severity: "warning",
  title: "Sam's void rate is 9.0% vs 2.0% here",
  explanation: "Over the last 28 days Sam had 7 voids.",
  evidence: { server_rate_bp: 900, events: 7 },
  model_version: "vault-rules-1",
  confidence_bp: null,
  payload: {},
  source: "rule",
  status: "open",
  actionable: false,
  created_at: "2026-10-05T10:00:00Z",
  expires_at: null,
  snoozed_until: null,
  decided_by_name: "",
  decided_at: null,
  feedback: "",
  result: {},
  ...over,
});

const po = rec({
  id: "po1",
  domain: "atlas",
  kind: "atlas.purchase_order",
  severity: "info",
  title: "Order 1 items from Sysco (about $37.00)",
  actionable: true,
  evidence: { supplier_id: "s1", lead_time_days: 2 },
  payload: {
    supplier_id: "s1",
    lines: [
      {
        ingredient_id: "i1",
        ingredient_name: "Flour",
        purchase_unit_id: null,
        unit_name: "sack",
        quantity: "2",
        unit_price: 1850,
        why: "Flour: need 40 kg",
      },
    ],
  },
});

beforeEach(() => mutate.mockClear());

describe("recommendation card (PLT-07)", () => {
  it("shows the explanation and evidence, and a non-actionable alert can only be snoozed or marked handled", () => {
    renderWithSurface(<AlertCard rec={rec({})} />, ["alerts.view"]);
    expect(screen.getByText("Over the last 28 days Sam had 7 voids.")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Evidence (2)"));
    expect(screen.getByText("Server rate")).toBeInTheDocument();
    expect(screen.getByText("9.0%")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Snooze" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mark as handled" })).toBeInTheDocument();
  });

  it("dismisses with the typed reason as feedback", () => {
    renderWithSurface(<AlertCard rec={rec({})} />, ["alerts.view"]);
    fireEvent.click(screen.getByRole("button", { name: "Mark as handled" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/Why\?/), { target: { value: "Training shift" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Mark as handled" }));
    expect(mutate).toHaveBeenCalledWith({ action: "dismiss", id: "r1", feedback: "Training shift" }, expect.anything());
  });

  it("snoozes to a future time", () => {
    renderWithSurface(<AlertCard rec={rec({})} />, ["alerts.view"]);
    fireEvent.click(screen.getByRole("button", { name: "Snooze" }));
    fireEvent.click(screen.getByLabelText("24 hours"));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Snooze" }));
    const [input] = mutate.mock.calls[0] as [{ action: string; until: string }];
    expect(input.action).toBe("snooze");
    expect(new Date(input.until).getTime()).toBeGreaterThan(Date.now() + 23 * 3_600_000);
  });

  it("decided alerts show who decided and offer no actions", () => {
    renderWithSurface(
      <AlertCard
        rec={rec({
          status: "dismissed",
          decided_by_name: "Gina GM",
          decided_at: "2026-10-05T11:00:00Z",
          feedback: "Large party",
        })}
      />,
      ["alerts.view"],
    );
    expect(screen.getByText(/Gina GM decided this/)).toBeInTheDocument();
    expect(screen.getByText(/Reason: Large party/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Snooze" })).not.toBeInTheDocument();
  });
});

describe("suggested purchase order card (AI-ATLAS)", () => {
  it("approves the draft as suggested, with no payload override", () => {
    renderWithSurface(<AlertCard rec={po} />, ["alerts.view"]);
    expect(screen.getByLabelText("Quantity of Flour")).toHaveValue("2");
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    expect(mutate).toHaveBeenCalledWith({ action: "approve", id: "po1", payload: undefined }, expect.anything());
  });

  it("sends the adjusted quantities and blocks invalid ones", () => {
    renderWithSurface(<AlertCard rec={po} />, ["alerts.view"]);
    const qty = screen.getByLabelText("Quantity of Flour");
    fireEvent.change(qty, { target: { value: "x" } });
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    fireEvent.change(qty, { target: { value: "3" } });
    expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve" }));
    const [input] = mutate.mock.calls[0] as [{ payload: { lines: { quantity: string }[] } }];
    expect(input.payload.lines[0].quantity).toBe("3");
  });
});

describe("AI-HOST badges", () => {
  const risk = (level: NoShowRisk["level"]): NoShowRisk => ({
    reservation_id: "res1",
    party_size: 4,
    starts_at: "2026-10-05T19:00:00Z",
    status: "booked",
    score: 72,
    level,
    reasons: [{ factor: "history", points: 40, detail: "2 earlier no-shows" }],
  });

  it("shows medium and high risk with the reasons, and stays quiet for low risk on the host stand", () => {
    const first = renderWithSurface(<NoShowRiskBadge risk={risk("high")} detailed />);
    expect(screen.getByText("High no-show risk")).toBeInTheDocument();
    expect(screen.getByText(/2 earlier no-shows \(\+40\)/)).toBeInTheDocument();
    first.unmount();
    renderWithSurface(<NoShowRiskBadge risk={risk("low")} />);
    expect(screen.queryByText("Low no-show risk")).not.toBeInTheDocument();
  });

  it("shows the waitlist ETA with its reason, or nothing without one", () => {
    const eta = {
      entry_id: "w1",
      party_size: 2,
      position: 1,
      status: "waiting",
      quoted_minutes: 15,
      waited_minutes: 5,
      eta_minutes: 12,
      eta_at: "2026-10-05T19:12:00Z",
      table_id: null,
      table_name: "T4",
      explanation: "T4 turns in about 12 min.",
    };
    const first = renderWithSurface(<WaitEtaLine eta={eta} />);
    expect(screen.getByText("About 12 min")).toBeInTheDocument();
    expect(screen.getByText("T4 turns in about 12 min.")).toBeInTheDocument();
    first.unmount();
    renderWithSurface(<WaitEtaLine eta={undefined} />);
    expect(screen.queryByText("About 12 min")).not.toBeInTheDocument();
  });
});
