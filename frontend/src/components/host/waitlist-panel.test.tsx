import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { WaitlistEntry } from "@/lib/api/floor";

import { renderWithSurface } from "./test-utils";
import { WaitlistPanel } from "./waitlist-panel";

const entry = (over: Partial<WaitlistEntry>): WaitlistEntry => ({
  id: "w1",
  guest_id: null,
  name: "Linus",
  phone: "+15550100009",
  party_size: 2,
  quoted_minutes: 15,
  status: "waiting",
  notes: "",
  created_at: "2026-10-04T18:00:00Z",
  notified_at: null,
  seated_at: null,
  actual_wait_minutes: null,
  ...over,
});

describe("WaitlistPanel (FOH-04, J-06)", () => {
  const props = {
    now: new Date("2026-10-04T18:20:00Z"),
    canManage: true,
    canSeatParties: true,
    onAdd: () => {},
    onSeat: () => {},
  };

  it("shows quoted vs actual wait and notifies the guest", () => {
    const onAction = vi.fn();
    renderWithSurface(<WaitlistPanel {...props} rows={[entry({})]} syncingIds={new Set()} onAction={onAction} />);
    expect(screen.getByText("Quoted 15 min")).toBeInTheDocument();
    expect(screen.getByText("Waiting 20 min, over quote")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Notify Linus" }));
    expect(onAction).toHaveBeenCalledWith(expect.objectContaining({ id: "w1" }), "notify");
  });

  it("cannot text a party without a phone, and waits for unsynced entries", () => {
    renderWithSurface(
      <WaitlistPanel
        {...props}
        rows={[entry({ id: "w2", name: "Ada", phone: "" }), entry({ id: "local", name: "Bo" })]}
        syncingIds={new Set(["local"])}
        onAction={() => {}}
      />,
    );
    expect(screen.getByRole("button", { name: "Notify Ada" })).toBeDisabled();
    expect(screen.getByText("No phone number, so no text can be sent.")).toBeInTheDocument();
    expect(screen.getByText("Syncing")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Seat Bo" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Seat Ada" })).toBeEnabled();
  });

  it("shows an empty state with the add action", () => {
    const onAdd = vi.fn();
    renderWithSurface(<WaitlistPanel {...props} onAdd={onAdd} rows={[]} syncingIds={new Set()} onAction={() => {}} />);
    expect(screen.getByText("Nobody waiting")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add to waitlist" }));
    expect(onAdd).toHaveBeenCalled();
  });
});
