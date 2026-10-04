import { minutesBetween } from "../time";

interface EntryLike {
  clock_in: string;
  clock_out: string | null;
  breaks: readonly { started_at: string; ended_at: string | null; paid: boolean }[];
}

/**
 * Worked minutes for a time entry, as the backend counts them: clock-in to clock-out (or now
 * while still clocked in) minus unpaid breaks; an open break runs to the same end.
 */
export function workedMinutes(entry: EntryLike, nowIso: string): number {
  const end = entry.clock_out ?? nowIso;
  let total = minutesBetween(entry.clock_in, end);
  for (const b of entry.breaks) {
    if (!b.paid) total -= minutesBetween(b.started_at, b.ended_at ?? end);
  }
  return Math.max(0, total);
}

/** Minutes on break, split into paid and unpaid. */
export function breakMinutes(entry: EntryLike, nowIso: string): { paid: number; unpaid: number } {
  const end = entry.clock_out ?? nowIso;
  let paid = 0;
  let unpaid = 0;
  for (const b of entry.breaks) {
    const m = minutesBetween(b.started_at, b.ended_at ?? end);
    if (b.paid) paid += m;
    else unpaid += m;
  }
  return { paid, unpaid };
}

/** Sum of a column of timesheet rows. */
export function sumBy<T>(rows: readonly T[], pick: (row: T) => number): number {
  return rows.reduce((acc, row) => acc + pick(row), 0);
}
