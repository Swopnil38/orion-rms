import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { renderWithSurface } from "@/components/host/test-utils";
import type { Floor, TableState } from "@/lib/api/floor";

import { FloorLegend, FloorMap } from "./floor-map";

const row = (id: string, name: string, state: string, extra: Partial<TableState> = {}): TableState => ({
  table: { id, floor_plan_id: "p1", name, seats_max: 4, x: 0, y: 0, width: 80, height: 80, shape: "square" },
  section_name: "Section A",
  state,
  seating: null,
  upcoming: null,
  ...extra,
});

const floor: Floor = {
  plans: [{ id: "p1", name: "Main room", sort_order: 0 }],
  sections: [],
  tables: [
    row("t1", "1", "available"),
    row("t2", "2", "seated", {
      seating: {
        id: "s1",
        table_ids: ["t2"],
        covers: 3,
        status: "seated",
        seated_at: "2026-10-04T18:00:00Z",
        guest_id: null,
        guest_name: "Grace Hopper",
        reservation_id: null,
        server_id: 1,
        server_name: "Sofia Server",
        notes: "",
      },
    }),
    row("t3", "3", "needs_cleaning"),
    { ...row("t9", "9", "available"), table: { ...row("t9", "9", "available").table, floor_plan_id: "other" } },
  ],
};

describe("FloorMap (FOH-02)", () => {
  it("names each table's state, party, timer and server for screen readers", () => {
    renderWithSurface(<FloorMap floor={floor} planId="p1" now={new Date("2026-10-04T18:42:00Z")} onTable={() => {}} />);
    expect(screen.getByRole("button", { name: /Table 1: Available, 4 seats/ })).toBeInTheDocument();
    const seated = screen.getByRole("button", { name: /Table 2: Seated/ });
    expect(seated).toHaveAccessibleName(/party of 3, seated 42 minutes, Grace Hopper, Server Sofia Server/);
    expect(seated).toHaveTextContent("3 ppl · 42m");
    expect(screen.getByRole("button", { name: /Table 3: Needs cleaning/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Table 9/ })).not.toBeInTheDocument();
  });

  it("marks selection while seating and ignores taps on occupied tables", () => {
    const onTable = vi.fn();
    renderWithSurface(
      <FloorMap
        floor={floor}
        planId="p1"
        now={null}
        selectedIds={["t1"]}
        onTable={onTable}
        isDisabled={(r) => r.state === "seated"}
      />,
    );
    expect(screen.getByRole("button", { name: /Table 1:/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /Table 3:/ })).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(screen.getByRole("button", { name: /Table 2:/ }));
    expect(onTable).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /Table 3:/ }));
    expect(onTable).toHaveBeenCalledWith(expect.objectContaining({ state: "needs_cleaning" }));
  });

  it("has a legend naming every state", () => {
    renderWithSurface(<FloorLegend />);
    for (const label of [
      "Available",
      "Reserved soon",
      "Seated",
      "Ordered",
      "Mains out",
      "Check dropped",
      "Paid",
      "Needs cleaning",
    ]) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
  });
});
