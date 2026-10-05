import { addDays, daysBetween } from "@/components/staff/time";
import type { ExpenseCategory, ExpenseWrite } from "@/lib/api/finance";
import { parseMoneyInput } from "@/components/staff/money-input";

/** The server allows at most this many days (inclusive of both ends) in one report. */
export const MAX_PERIOD_DAYS = 366;

export type PresetKey = "month" | "lastMonth" | "last30" | "custom";

export interface Period {
  start: string;
  end: string;
}

/** First day of the month of ``day`` ("2026-10-17" → "2026-10-01"). */
export function monthStart(day: string): string {
  return `${day.slice(0, 7)}-01`;
}

/** Last day of the month of ``day`` ("2026-02-10" → "2026-02-28"). */
export function monthEnd(day: string): string {
  const [y, m] = day.split("-").map(Number);
  const next = m === 12 ? `${y + 1}-01-01` : `${y}-${String(m + 1).padStart(2, "0")}-01`;
  return addDays(next, -1);
}

export function presetPeriod(key: Exclude<PresetKey, "custom">, today: string): Period {
  switch (key) {
    case "month":
      return { start: monthStart(today), end: today };
    case "lastMonth": {
      const lastOfPrevious = addDays(monthStart(today), -1);
      return { start: monthStart(lastOfPrevious), end: lastOfPrevious };
    }
    case "last30":
      return { start: addDays(today, -29), end: today };
  }
}

/** Which preset (if any) a period equals, so the picker can highlight it. */
export function presetOf(period: Period, today: string): PresetKey {
  for (const key of ["month", "lastMonth", "last30"] as const) {
    const p = presetPeriod(key, today);
    if (p.start === period.start && p.end === period.end) return key;
  }
  return "custom";
}

export type PeriodError = "missing" | "order" | "tooLong";

/** Why a range cannot be requested, or null when it can. Mirrors the server's rules. */
export function periodError(period: Period): PeriodError | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(period.start) || !/^\d{4}-\d{2}-\d{2}$/.test(period.end)) return "missing";
  if (period.end < period.start) return "order";
  if (daysBetween(period.start, period.end) + 1 > MAX_PERIOD_DAYS) return "tooLong";
  return null;
}

/** Basis points the actual cost runs above (+) or below (−) the theoretical. */
export type VarianceTone = "danger" | "warning" | "success" | "neutral";

/** Over the recipe: bad. More than 2 points over is urgent; any amount under is fine. */
export function varianceTone(varianceBp: number | null | undefined): VarianceTone {
  if (varianceBp == null || varianceBp === 0) return "neutral";
  if (varianceBp > 200) return "danger";
  if (varianceBp > 0) return "warning";
  return "success";
}

export interface ExpenseDraft {
  category: ExpenseCategory;
  amount: string;
  /** "month" uses ``month`` ("YYYY-MM"); "range" uses ``start`` and ``end``. */
  mode: "month" | "range";
  month: string;
  start: string;
  end: string;
  note: string;
}

export type ExpenseErrors = Partial<Record<"amount" | "month" | "start" | "end", "required" | "invalid" | "order">>;

/** The request body for an expense, or the field errors. Amounts are parsed without floats. */
export function expenseBody(
  draft: ExpenseDraft,
  currency: string,
): { body: ExpenseWrite; errors?: undefined } | { body?: undefined; errors: ExpenseErrors } {
  const errors: ExpenseErrors = {};
  const amount = draft.amount.trim() === "" ? null : parseMoneyInput(draft.amount, currency);
  if (draft.amount.trim() === "") errors.amount = "required";
  else if (amount === null || amount <= 0) errors.amount = "invalid";
  if (draft.mode === "month") {
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(draft.month)) errors.month = "required";
  } else {
    if (!draft.start) errors.start = "required";
    if (!draft.end) errors.end = "required";
    if (draft.start && draft.end && draft.end < draft.start) errors.end = "order";
  }
  if (Object.keys(errors).length > 0 || amount === null) return { errors };
  const body: ExpenseWrite = {
    category: draft.category,
    amount: { amount, currency },
    note: draft.note.trim(),
    ...(draft.mode === "month" ? { month: draft.month } : { period_start: draft.start, period_end: draft.end }),
  };
  return { body };
}
