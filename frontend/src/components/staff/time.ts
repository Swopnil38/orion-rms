/**
 * Date and time helpers for staff screens. Shifts, entries and schedules are stored as UTC
 * instants but read and entered in the location's time zone, whatever the browser's zone is.
 * Calendar dates are plain ``YYYY-MM-DD`` strings and use UTC arithmetic so DST never shifts them.
 */

const MS_PER_DAY = 86_400_000;

function parseDate(date: string): number {
  const [y, m, d] = date.split("-").map(Number);
  return Date.UTC(y, m - 1, d);
}

function formatDate(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

export function addDays(date: string, days: number): string {
  return formatDate(parseDate(date) + days * MS_PER_DAY);
}

/** 0 = Monday … 6 = Sunday, matching the backend's ``weekday()``. */
export function weekdayOf(date: string): number {
  return (new Date(parseDate(date)).getUTCDay() + 6) % 7;
}

export function mondayOf(date: string): string {
  return addDays(date, -weekdayOf(date));
}

export function weekDays(weekStart: string): string[] {
  return Array.from({ length: 7 }, (_, i) => addDays(weekStart, i));
}

export function daysBetween(from: string, to: string): number {
  return Math.round((parseDate(to) - parseDate(from)) / MS_PER_DAY);
}

const partsCache = new Map<string, Intl.DateTimeFormat>();

function partsFormatter(timeZone: string): Intl.DateTimeFormat {
  let f = partsCache.get(timeZone);
  if (!f) {
    f = new Intl.DateTimeFormat("en-US", {
      timeZone,
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
    partsCache.set(timeZone, f);
  }
  return f;
}

interface WallClock {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
  second: number;
}

function wallClock(epochMs: number, timeZone: string): WallClock {
  const out: Record<string, number> = {};
  for (const p of partsFormatter(timeZone).formatToParts(new Date(epochMs))) {
    if (p.type !== "literal") out[p.type] = Number(p.value);
  }
  return {
    year: out.year,
    month: out.month,
    day: out.day,
    hour: out.hour === 24 ? 0 : out.hour,
    minute: out.minute,
    second: out.second,
  };
}

/** Offset of ``timeZone`` from UTC at an instant, in ms (positive east of Greenwich). */
export function zoneOffsetMs(epochMs: number, timeZone: string): number {
  const w = wallClock(epochMs, timeZone);
  const asUtc = Date.UTC(w.year, w.month - 1, w.day, w.hour, w.minute, w.second);
  return asUtc - Math.floor(epochMs / 1000) * 1000;
}

const pad = (n: number) => String(n).padStart(2, "0");

/** The location-local calendar date and ``HH:MM`` time of an instant. */
export function toZoned(iso: string, timeZone: string): { date: string; time: string; minutes: number } {
  const w = wallClock(Date.parse(iso), timeZone);
  return {
    date: `${w.year}-${pad(w.month)}-${pad(w.day)}`,
    time: `${pad(w.hour)}:${pad(w.minute)}`,
    minutes: w.hour * 60 + w.minute,
  };
}

/** The UTC instant (ISO string) for a wall-clock date and ``HH:MM`` time in ``timeZone``. */
export function fromZoned(date: string, time: string, timeZone: string): string {
  const [h, m] = time.split(":").map(Number);
  const wall = parseDate(date) + (h * 60 + m) * 60_000;
  // Two passes: the offset at the first guess is right except right next to a DST change.
  const guess = wall - zoneOffsetMs(wall, timeZone);
  return new Date(wall - zoneOffsetMs(guess, timeZone)).toISOString().replace(".000Z", "Z");
}

/** Today's calendar date in ``timeZone``. */
export function todayIn(timeZone: string, now: Date = new Date()): string {
  return toZoned(now.toISOString(), timeZone).date;
}

/**
 * The location's business day right now: before the cutoff (e.g. 04:00) it is still the
 * previous calendar day, so a late close lands on the night it belongs to.
 */
export function businessDayIn(timeZone: string, cutoff: string, now: Date = new Date()): string {
  const local = toZoned(now.toISOString(), timeZone);
  const [h, m] = cutoff.split(":").map(Number);
  return local.minutes < h * 60 + (m || 0) ? addDays(local.date, -1) : local.date;
}

export function minutesBetween(startIso: string, endIso: string): number {
  return Math.max(0, Math.round((Date.parse(endIso) - Date.parse(startIso)) / 60_000));
}

/** Paid minutes of a scheduled shift: its length minus its unpaid break. */
export function paidMinutes(shift: { starts_at: string; ends_at: string; break_minutes?: number }): number {
  return Math.max(0, minutesBetween(shift.starts_at, shift.ends_at) - (shift.break_minutes ?? 0));
}

/**
 * Minutes as decimal hours with two places ("7.50"), computed with integers so payroll
 * numbers never pick up floating-point noise. Rounds half up to the nearest 0.01 h.
 */
export function minutesToHours(minutes: number): string {
  const sign = minutes < 0 ? "-" : "";
  const abs = Math.abs(Math.trunc(minutes));
  const hundredths = Math.floor((abs * 100 + 30) / 60);
  return `${sign}${Math.floor(hundredths / 100)}.${pad(hundredths % 100)}`;
}

/** Minutes as ``h:mm`` for durations shown to staff ("7:30"). */
export function minutesToClock(minutes: number): string {
  const abs = Math.max(0, Math.trunc(minutes));
  return `${Math.floor(abs / 60)}:${pad(abs % 60)}`;
}
