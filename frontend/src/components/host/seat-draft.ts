import { tableStateKey, type Reservation, type TableState, type WaitlistEntry } from "@/lib/api/floor";
import { isOccupied } from "@/components/floor/table-state";

/** The party the host is about to seat (J-05 reservation, J-06 waitlist, or a walk-in). */
export type SeatDraft =
  | { kind: "reservation"; reservation: Reservation }
  | { kind: "waitlist"; entry: WaitlistEntry }
  | { kind: "walkin"; guest: { id: string; display_name: string } | null };

export function draftCovers(draft: SeatDraft): number {
  if (draft.kind === "reservation") return draft.reservation.party_size;
  if (draft.kind === "waitlist") return draft.entry.party_size;
  return 2;
}

export function draftGuestId(draft: SeatDraft): string | null {
  if (draft.kind === "reservation") return draft.reservation.guest_id;
  if (draft.kind === "waitlist") return draft.entry.guest_id;
  return draft.guest?.id ?? null;
}

export function draftName(draft: SeatDraft): string | null {
  if (draft.kind === "reservation") return draft.reservation.guest_name;
  if (draft.kind === "waitlist") return draft.entry.name;
  return draft.guest?.display_name ?? null;
}

/** Tables the booking holds, to preselect when seating a reservation. */
export function draftTableIds(draft: SeatDraft, floorTables: readonly TableState[]): string[] {
  if (draft.kind !== "reservation") return [];
  return draft.reservation.table_ids.filter((id) =>
    floorTables.some((row) => row.table.id === id && !isOccupied(tableStateKey(row.state))),
  );
}

/** A table can take a new party unless someone is sitting there. */
export function canSeatAt(row: TableState): boolean {
  return !isOccupied(tableStateKey(row.state));
}

/** Toggle a table in the selection; several tables seat one party combined. */
export function toggleTable(ids: readonly string[], id: string): string[] {
  return ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id];
}

/** Seats at the chosen tables and whether the party fits. */
export function seatFit(rows: readonly TableState[], ids: readonly string[], covers: number) {
  const chosen = rows.filter((row) => ids.includes(row.table.id ?? ""));
  const capacity = chosen.reduce((sum, row) => sum + (row.table.seats_max ?? 0), 0);
  const combinable = chosen.length < 2 || chosen.every((row) => row.table.combinable !== false);
  const reservedForOthers = chosen.some((row) => tableStateKey(row.state) === "reserved");
  return {
    capacity,
    tooSmall: chosen.length > 0 && capacity < covers,
    combinable,
    reservedForOthers,
    names: chosen.map((row) => row.table.name).join(" + "),
  };
}
