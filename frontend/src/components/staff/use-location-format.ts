"use client";

import { useMemo, useState } from "react";

import { useSurface } from "@/lib/surface";

import { businessDayIn, minutesToClock, minutesToHours, mondayOf } from "./time";

/**
 * Date, time and percentage formatters bound to the location's locale and time zone (Design
 * System §3.3), so a manager abroad still sees the restaurant's own clock.
 */
export function useLocationFormat() {
  const { location } = useSurface();
  const locale = location.locale || "en-US";
  const timeZone = location.timezone || "UTC";
  return useMemo(() => {
    const time = new Intl.DateTimeFormat(locale, { timeZone, hour: "numeric", minute: "2-digit" });
    const dateTime = new Intl.DateTimeFormat(locale, {
      timeZone,
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
    const dateTimeFull = new Intl.DateTimeFormat(locale, {
      timeZone,
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
      second: "2-digit",
    });
    // Calendar dates are zone-free; format them at UTC noon so no zone can move the day.
    const dayShort = new Intl.DateTimeFormat(locale, { timeZone: "UTC", weekday: "short", day: "numeric" });
    const dayLong = new Intl.DateTimeFormat(locale, {
      timeZone: "UTC",
      weekday: "long",
      month: "long",
      day: "numeric",
    });
    const dateMedium = new Intl.DateTimeFormat(locale, {
      timeZone: "UTC",
      month: "short",
      day: "numeric",
      year: "numeric",
    });
    const weekdayName = new Intl.DateTimeFormat(locale, { timeZone: "UTC", weekday: "long" });
    const percent = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 });
    const number = new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });
    const signed = new Intl.NumberFormat(locale, { style: "percent", signDisplay: "exceptZero" });
    const atNoon = (date: string) => new Date(`${date}T12:00:00Z`);
    return {
      locale,
      timeZone,
      time: (iso: string) => time.format(new Date(iso)),
      timeRange: (startIso: string, endIso: string) =>
        `${time.format(new Date(startIso))} – ${time.format(new Date(endIso))}`,
      dateTime: (iso: string) => dateTime.format(new Date(iso)),
      dateTimeFull: (iso: string) => dateTimeFull.format(new Date(iso)),
      dayShort: (date: string) => dayShort.format(atNoon(date)),
      dayLong: (date: string) => dayLong.format(atNoon(date)),
      date: (date: string) => dateMedium.format(atNoon(date)),
      /** 0 = Monday. 2024-01-01 was a Monday. */
      weekday: (index: number) => weekdayName.format(atNoon(`2024-01-0${index + 1}`)),
      /** Basis points as a percentage ("12.3%"), or an em dash when unknown. */
      percentBp: (bp: number | null | undefined) => (bp == null ? "—" : percent.format(bp / 10_000)),
      number: (value: number) => number.format(value),
      /** Whole percent with a sign ("+12%", "−8%", "0%"). */
      signedPercent: (wholePercent: number) => signed.format(wholePercent / 100),
      hours: (minutes: number) => minutesToHours(minutes),
      clock: (minutes: number) => minutesToClock(minutes),
    };
  }, [locale, timeZone]);
}

export type LocationFormat = ReturnType<typeof useLocationFormat>;

/** The location's current business day and the Monday of its week, fixed for this mount. */
export function useBusinessDay(): { today: string; thisWeek: string } {
  const { location } = useSurface();
  const [value] = useState(() => {
    const today = businessDayIn(location.timezone || "UTC", location.business_day_cutoff || "00:00");
    return { today, thisWeek: mondayOf(today) };
  });
  return value;
}
