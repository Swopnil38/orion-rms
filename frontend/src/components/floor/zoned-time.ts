/**
 * Wall-clock date/time in a location's time zone <-> ISO instants. Bookings are entered in the
 * restaurant's local time whatever the device's own time zone is.
 */

interface WallParts {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
}

function partsIn(utcMs: number, timeZone: string): WallParts {
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
  const get = (type: string) => Number(fmt.formatToParts(new Date(utcMs)).find((p) => p.type === type)?.value ?? 0);
  return { year: get("year"), month: get("month"), day: get("day"), hour: get("hour"), minute: get("minute") };
}

function offsetMs(utcMs: number, timeZone: string): number {
  const p = partsIn(utcMs, timeZone);
  const asUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute);
  return asUtc - Math.floor(utcMs / 60_000) * 60_000;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** "2026-10-04" + "19:30" in ``timeZone`` -> ISO instant (UTC). */
export function zonedToIso(date: string, time: string, timeZone: string): string {
  const [y, m, d] = date.split("-").map(Number);
  const [hh, mm] = time.split(":").map(Number);
  const guess = Date.UTC(y ?? 1970, (m ?? 1) - 1, d ?? 1, hh ?? 0, mm ?? 0);
  const first = guess - offsetMs(guess, timeZone);
  const second = guess - offsetMs(first, timeZone);
  return new Date(second).toISOString();
}

/** ISO instant -> { date: "YYYY-MM-DD", time: "HH:mm" } on the wall clock in ``timeZone``. */
export function isoToZoned(iso: string, timeZone: string): { date: string; time: string } {
  const p = partsIn(new Date(iso).getTime(), timeZone);
  return { date: `${p.year}-${pad(p.month)}-${pad(p.day)}`, time: `${pad(p.hour)}:${pad(p.minute)}` };
}

/** Today's calendar date in ``timeZone``. */
export function todayIn(timeZone: string, now: Date = new Date()): string {
  return isoToZoned(now.toISOString(), timeZone).date;
}

/** The next quarter hour after ``now`` in ``timeZone`` as "HH:mm" plus its date. */
export function nextQuarterHour(timeZone: string, now: Date = new Date()): { date: string; time: string } {
  const ms = Math.ceil(now.getTime() / (15 * 60_000)) * 15 * 60_000;
  return isoToZoned(new Date(ms).toISOString(), timeZone);
}

/** Whole minutes from ``iso`` to ``now`` (never negative). */
export function minutesSince(iso: string, now: Date): number {
  return Math.max(0, Math.floor((now.getTime() - new Date(iso).getTime()) / 60_000));
}

/**
 * The business day a wall-clock moment belongs to: before the cutoff (e.g. "04:00:00") it is still
 * the previous calendar day, matching how the server groups bookings and sales.
 */
export function businessDayOfWall(date: string, time: string, cutoff: string): string {
  const [h = 0, m = 0] = cutoff.split(":").map(Number);
  const [hh = 0, mm = 0] = time.split(":").map(Number);
  if (hh * 60 + mm >= h * 60 + m) return date;
  const d = new Date(`${date}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
}

/**
 * Where a new booking starts by default. Viewing the current business day, it is the next quarter
 * hour on the real clock (which after midnight is already the next calendar date); viewing any
 * other day, it is that day at the next quarter hour's time of day.
 */
export function defaultBookingStart(
  timeZone: string,
  cutoff: string,
  viewedDay?: string,
  now: Date = new Date(),
): { date: string; time: string } {
  const next = nextQuarterHour(timeZone, now);
  if (!viewedDay || businessDayOfWall(next.date, next.time, cutoff) === viewedDay) return next;
  return { date: viewedDay, time: next.time };
}
