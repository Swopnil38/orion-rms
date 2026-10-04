import type { Ticket, TicketItem } from "./board-model";

/** Ticket fixtures for KDS unit tests. */
let n = 0;
export function makeItem(overrides: Partial<TicketItem> = {}): TicketItem {
  n += 1;
  return {
    id: `item-${n}`,
    order_item_id: `oi-${n}`,
    name: "Bistro burger",
    quantity: 1,
    seat: 1,
    course: "main",
    modifiers: [],
    notes: "",
    allergy: "",
    allergy_acknowledged: false,
    status: "pending",
    ready: false,
    ...overrides,
  };
}

export function makeTicket(overrides: Partial<Ticket> = {}): Ticket {
  n += 1;
  return {
    id: `ticket-${n}`,
    station_id: "grill",
    check_id: "check-1",
    check_number: 101,
    mode: "table",
    table_label: "12",
    server_name: "Sofia",
    status: "new",
    fired_at: "2026-10-04T18:00:00Z",
    done_at: null,
    recalled_at: null,
    age_seconds: 0,
    aging: "green",
    version: 1,
    items: [makeItem()],
    ...overrides,
  };
}
