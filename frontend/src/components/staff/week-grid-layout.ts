import { addDays, daysBetween, fromZoned, paidMinutes, toZoned } from "./time";

export interface GridShift {
  id: string;
  user_id?: number | null;
  user_name: string;
  role: string;
  starts_at: string;
  ends_at: string;
  break_minutes: number;
  status: string;
  conflicts: readonly string[];
}

export interface GridPerson {
  user_id: number;
  name: string;
  roles: readonly string[];
}

export interface GridRow<S extends GridShift> {
  /** "open" for unassigned shifts, otherwise ``user-<id>``. */
  key: string;
  userId: number | null;
  name: string;
  roles: readonly string[];
  /** Seven cells, Monday first; each sorted by start time. */
  cells: S[][];
  /** Paid scheduled minutes for the week. */
  minutes: number;
  conflictCount: number;
}

export interface WeekGrid<S extends GridShift> {
  rows: GridRow<S>[];
  dayMinutes: number[];
  draftCount: number;
  conflictCount: number;
}

/**
 * Lays a week of shifts out as person × day (STF-03). A shift belongs to the day it starts on
 * in the location's time zone, so an overnight close stays on the evening it began. The open
 * shifts row comes first, then everyone on the team by name; someone with shifts who is no
 * longer on the team still gets a row so nothing is hidden.
 */
export function buildWeekGrid<S extends GridShift>({
  weekStart,
  shifts,
  people,
  timeZone,
}: {
  weekStart: string;
  shifts: readonly S[];
  people: readonly GridPerson[];
  timeZone: string;
}): WeekGrid<S> {
  const rows = new Map<string, GridRow<S>>();
  const blank = (key: string, userId: number | null, name: string, roles: readonly string[]): GridRow<S> => ({
    key,
    userId,
    name,
    roles,
    cells: Array.from({ length: 7 }, () => []),
    minutes: 0,
    conflictCount: 0,
  });
  rows.set("open", blank("open", null, "", []));
  for (const p of [...people].sort((a, b) => a.name.localeCompare(b.name))) {
    rows.set(`user-${p.user_id}`, blank(`user-${p.user_id}`, p.user_id, p.name, p.roles));
  }
  const dayMinutes = Array.from({ length: 7 }, () => 0);
  let draftCount = 0;
  let conflictCount = 0;
  for (const shift of shifts) {
    const day = daysBetween(weekStart, toZoned(shift.starts_at, timeZone).date);
    if (day < 0 || day > 6) continue;
    const key = shift.user_id == null ? "open" : `user-${shift.user_id}`;
    let row = rows.get(key);
    if (!row) {
      row = blank(key, shift.user_id ?? null, shift.user_name, [shift.role]);
      rows.set(key, row);
    }
    row.cells[day].push(shift);
    const minutes = paidMinutes(shift);
    row.minutes += minutes;
    dayMinutes[day] += minutes;
    if (shift.conflicts.length) {
      row.conflictCount += 1;
      conflictCount += 1;
    }
    if (shift.status === "draft") draftCount += 1;
  }
  for (const row of rows.values()) {
    for (const cell of row.cells) cell.sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
  }
  return { rows: [...rows.values()], dayMinutes, draftCount, conflictCount };
}

/**
 * Where a shift lands when dragged to another day: same wall-clock start and end in the
 * location's time zone (so a DST change does not move it by an hour), shifted by whole days.
 */
export function moveByDays(
  shift: { starts_at: string; ends_at: string },
  days: number,
  timeZone: string,
): { starts_at: string; ends_at: string } {
  const start = toZoned(shift.starts_at, timeZone);
  const end = toZoned(shift.ends_at, timeZone);
  return {
    starts_at: fromZoned(addDays(start.date, days), start.time, timeZone),
    ends_at: fromZoned(addDays(end.date, days), end.time, timeZone),
  };
}
