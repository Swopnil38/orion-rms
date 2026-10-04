import type { Reservation, ReservationSettings, ReservationStatus, WaitlistEntry } from "@/lib/api/floor";

import { minutesSince } from "./zoned-time";

/** Default booking length for a party, mirroring the server (FOH-03 "duration by party size"). */
export function durationFor(
  settings: Pick<ReservationSettings, "durations" | "default_duration_minutes">,
  size: number,
) {
  const sizes = Object.keys(settings.durations)
    .map(Number)
    .filter((n) => Number.isFinite(n))
    .sort((a, b) => a - b);
  for (const s of sizes) {
    if (size <= s) return settings.durations[String(s)] ?? settings.default_duration_minutes;
  }
  return settings.default_duration_minutes;
}

const WAITING: readonly ReservationStatus[] = ["booked", "confirmed", "arrived"];

/** Still to be seated today, earliest first (arrived parties first within a time). */
export function upcoming(rows: readonly Reservation[]): Reservation[] {
  return rows
    .filter((r) => WAITING.includes(r.status))
    .sort(
      (a, b) =>
        a.starts_at.localeCompare(b.starts_at) || Number(b.status === "arrived") - Number(a.status === "arrived"),
    );
}

/** Seated, completed, canceled and no-show bookings of the day. */
export function finished(rows: readonly Reservation[]): Reservation[] {
  return rows.filter((r) => !WAITING.includes(r.status)).sort((a, b) => a.starts_at.localeCompare(b.starts_at));
}

export function canArrive(r: Reservation) {
  return r.status === "booked" || r.status === "confirmed";
}

export function canSeat(r: Reservation) {
  return WAITING.includes(r.status);
}

export function canCancel(r: Reservation) {
  return WAITING.includes(r.status);
}

export function canEdit(r: Reservation) {
  return WAITING.includes(r.status);
}

/** The server only accepts a no-show once the booking's time has passed. */
export function canNoShow(r: Reservation, now: Date) {
  return (r.status === "booked" || r.status === "confirmed") && new Date(r.starts_at).getTime() <= now.getTime();
}

/** Past its time and not arrived yet (the server marks lateness on arrival). */
export function isRunningLate(r: Reservation, now: Date, lateAfterMinutes: number) {
  return (
    (r.status === "booked" || r.status === "confirmed") &&
    now.getTime() > new Date(r.starts_at).getTime() + lateAfterMinutes * 60_000
  );
}

/** Minutes waited so far and whether the quote has been passed (FOH-04, quoted vs actual). */
export function waitProgress(entry: WaitlistEntry, now: Date) {
  const waited = minutesSince(entry.created_at, now);
  return { waited, overQuote: waited > entry.quoted_minutes };
}

export const QUOTE_PRESETS = [5, 10, 15, 20, 30, 45, 60] as const;
