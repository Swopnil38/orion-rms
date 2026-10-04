import type { CheckSummary, FloorTable } from "@/lib/api/orders";

/** Live table states (FOH-02) in the order the floor moves through them. */
export const TABLE_STATES = [
  "available",
  "reserved",
  "seated",
  "ordered",
  "mains_out",
  "check_dropped",
  "paid",
  "needs_cleaning",
] as const;
export type TableStateName = (typeof TABLE_STATES)[number];

/** Open checks on a table: by its live seating, or by table name for checks opened offline. */
export function checksForTable(table: FloorTable, checks: CheckSummary[]): CheckSummary[] {
  const seatingId = table.seating?.id ?? null;
  return checks.filter(
    (c) =>
      c.mode === "table" &&
      ((seatingId !== null && c.seating_id === seatingId) ||
        (c.seating_id === null && c.table_label === table.table.name)),
  );
}

/** What the tile shows. A table with an open check is at least "seated", even before the floor refreshes. */
export function displayState(table: FloorTable, openChecks: number): TableStateName {
  const state = (TABLE_STATES as readonly string[]).includes(table.state)
    ? (table.state as TableStateName)
    : "available";
  if (openChecks > 0 && (state === "available" || state === "reserved" || state === "needs_cleaning")) return "seated";
  return state;
}

/** Percent box for a table on the plan, so the map scales to any screen (drawn to plan scale). */
export function layoutBox(tables: FloorTable[]) {
  const right = Math.max(1, ...tables.map((t) => (t.table.x ?? 0) + (t.table.width ?? 80)));
  const bottom = Math.max(1, ...tables.map((t) => (t.table.y ?? 0) + (t.table.height ?? 80)));
  const pad = 20;
  const w = right + pad;
  const h = bottom + pad;
  return {
    aspect: w / h,
    place: (t: FloorTable) => ({
      left: `${(((t.table.x ?? 0) / w) * 100).toFixed(2)}%`,
      top: `${(((t.table.y ?? 0) / h) * 100).toFixed(2)}%`,
      width: `${(((t.table.width ?? 80) / w) * 100).toFixed(2)}%`,
      height: `${(((t.table.height ?? 80) / h) * 100).toFixed(2)}%`,
    }),
  };
}
