import type { JournalSyncStatus, MappingRow, ReconRow } from "@/lib/api/accounting";
import type { WebhookDeliveryStatus } from "@/lib/api/integrations";
import type { DeliveryOrderStatus, PartnerJobStatus } from "@/lib/api/partners";

export type Tone = "neutral" | "success" | "warning" | "danger" | "info";

/** next-intl treats "." as a path separator, so API values like "check.closed" map to "check_closed". */
export function msgKey(value: string): string {
  return value.replace(/[^a-zA-Z0-9]+/g, "_");
}

export type KeyState = "active" | "revoked" | "expired";
export function apiKeyState(key: { revoked_at: string | null; expires_at: string | null }, now: Date): KeyState {
  if (key.revoked_at) return "revoked";
  if (key.expires_at && new Date(key.expires_at) <= now) return "expired";
  return "active";
}

/** What a key looks like in lists once the plaintext is gone: the prefix is all we ever have. */
export function maskedKey(prefix: string): string {
  return `ok_${prefix}_${"•".repeat(8)}`;
}

/** Client-side check before the server's own: webhooks go to https URLs (localhost may use http). */
export type UrlProblem = "required" | "invalid" | "https";
export function webhookUrlProblem(raw: string): UrlProblem | null {
  const value = raw.trim();
  if (!value) return "required";
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    return "invalid";
  }
  if (url.protocol === "https:") return null;
  if (url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname)) return null;
  return url.protocol === "http:" ? "https" : "invalid";
}

export function deliveryTone(status: WebhookDeliveryStatus): Tone {
  return { pending: "info", delivered: "success", failed: "warning", dead: "danger" }[status] as Tone;
}

export function syncTone(status: JournalSyncStatus | string): Tone {
  switch (status) {
    case "synced":
      return "success";
    case "pending":
      return "info";
    case "failed":
      return "danger";
    case "blocked":
      return "warning";
    default:
      return "neutral";
  }
}

export function jobTone(status: PartnerJobStatus): Tone {
  return { pending: "warning", done: "success", dead: "danger" }[status] as Tone;
}

/** Account mapping completeness: how many of the posting keys have an account chosen. */
export function mappingProgress(rows: readonly Pick<MappingRow, "account_id">[]): { mapped: number; total: number } {
  return { mapped: rows.filter((r) => r.account_id !== "").length, total: rows.length };
}

/** Only the keys whose chosen account differs from what is saved are sent. */
export function changedMapping(
  rows: readonly MappingRow[],
  draft: Readonly<Record<string, string>>,
): { key: string; account_id: string }[] {
  return rows
    .filter((r) => r.key in draft && draft[r.key] !== r.account_id)
    .map((r) => ({ key: r.key, account_id: draft[r.key] ?? "" }));
}

/** A reconciled day is clean when it was synced and the books still say the same. */
export type ReconState = "matched" | "variance" | "not_synced" | "failed";
export function reconState(row: Pick<ReconRow, "status" | "matched" | "variance">): ReconState {
  if (row.matched) return "matched";
  if (row.status === "not_synced") return "not_synced";
  if (row.status === "synced") return "variance";
  return "failed";
}

export function reconTone(state: ReconState): Tone {
  return { matched: "success", variance: "warning", not_synced: "neutral", failed: "danger" }[state] as Tone;
}

export function varianceEntries(variance: Readonly<Record<string, number>>): [string, number][] {
  return Object.entries(variance).filter(([, v]) => v !== 0);
}

/** Calendar-day arithmetic on "YYYY-MM-DD" strings, zone-free. */
export function addDays(day: string, delta: number): string {
  const d = new Date(`${day}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + delta);
  return d.toISOString().slice(0, 10);
}
export function firstOfMonth(day: string): string {
  return `${day.slice(0, 8)}01`;
}
export function isDay(value: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) && !Number.isNaN(Date.parse(`${value}T12:00:00Z`));
}
/** The server refuses longer ranges; check here so the screen explains it first. */
export const MAX_RECON_DAYS = 31;
export type RangeProblem = "invalid" | "order" | "long";
export function rangeProblem(start: string, end: string): RangeProblem | null {
  if (!isDay(start) || !isDay(end)) return "invalid";
  if (end < start) return "order";
  const days = (Date.parse(`${end}T12:00:00Z`) - Date.parse(`${start}T12:00:00Z`)) / 86_400_000;
  return days >= MAX_RECON_DAYS ? "long" : null;
}

/** Google Reserve options, as the server stores them. */
export interface ReserveOptions {
  slot_minutes: number;
  service_start: string;
  service_end: string;
  max_party_size: number;
  lead_minutes: number;
  horizon_days: number;
}
export const RESERVE_DEFAULTS: ReserveOptions = {
  slot_minutes: 30,
  service_start: "17:00",
  service_end: "22:00",
  max_party_size: 8,
  lead_minutes: 60,
  horizon_days: 30,
};
const NUMERIC_KEYS = ["slot_minutes", "max_party_size", "lead_minutes", "horizon_days"] as const;

/** Saved options may be partial (or hold unknown keys); anything missing falls back to the default. */
export function readReserveOptions(raw: Readonly<Record<string, unknown>> | undefined): ReserveOptions {
  const out: ReserveOptions = { ...RESERVE_DEFAULTS };
  for (const key of NUMERIC_KEYS) {
    const v = raw?.[key];
    if (typeof v === "number" && Number.isInteger(v) && v > 0) out[key] = v;
  }
  for (const key of ["service_start", "service_end"] as const) {
    const v = raw?.[key];
    if (typeof v === "string" && /^\d{2}:\d{2}/.test(v)) out[key] = v.slice(0, 5);
  }
  return out;
}

export type ReserveField = keyof ReserveOptions;
export type ReserveProblem = "positive" | "step" | "span" | "time";

/** The same rules the server applies; returns a problem code per field, nothing when valid. */
export function reserveProblems(
  form: Readonly<Record<ReserveField, string>>,
): Partial<Record<ReserveField, ReserveProblem>> {
  const problems: Partial<Record<ReserveField, ReserveProblem>> = {};
  for (const key of NUMERIC_KEYS) {
    const raw = form[key].trim();
    if (!/^\d+$/.test(raw) || Number(raw) < 1) problems[key] = "positive";
  }
  if (!problems.slot_minutes) {
    const slot = Number(form.slot_minutes);
    if (slot % 5 !== 0 || slot > 240) problems.slot_minutes = "step";
  }
  const time = /^([01]\d|2[0-3]):[0-5]\d$/;
  if (!time.test(form.service_start)) problems.service_start = "time";
  if (!time.test(form.service_end)) problems.service_end = "time";
  if (!problems.service_start && !problems.service_end && form.service_end <= form.service_start) {
    problems.service_end = "span";
  }
  return problems;
}

export function reserveFromForm(form: Readonly<Record<ReserveField, string>>): ReserveOptions {
  return {
    slot_minutes: Number(form.slot_minutes),
    service_start: form.service_start,
    service_end: form.service_end,
    max_party_size: Number(form.max_party_size),
    lead_minutes: Number(form.lead_minutes),
    horizon_days: Number(form.horizon_days),
  };
}

/** How many bookable slots a day has under these options (ignoring lead time), for the preview line. */
export function slotsPerDay(o: Pick<ReserveOptions, "slot_minutes" | "service_start" | "service_end">): number {
  const minutes = (hhmm: string) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));
  const span = minutes(o.service_end) - minutes(o.service_start);
  return span > 0 && o.slot_minutes > 0 ? Math.ceil(span / o.slot_minutes) : 0;
}

export type OrderFilter = "attention" | "active" | "finished" | "all";
export const ORDER_FILTERS: readonly OrderFilter[] = ["attention", "active", "finished", "all"];

const ORDER_GROUP: Record<DeliveryOrderStatus, Exclude<OrderFilter, "all">> = {
  needs_mapping: "attention",
  pending_accept: "attention",
  failed: "attention",
  accepted: "active",
  ready: "active",
  picked_up: "active",
  completed: "finished",
  rejected: "finished",
  canceled: "finished",
};

export function orderInFilter(status: DeliveryOrderStatus, filter: OrderFilter): boolean {
  return filter === "all" || ORDER_GROUP[status] === filter;
}

export function orderTone(status: DeliveryOrderStatus): Tone {
  const tones: Record<DeliveryOrderStatus, Tone> = {
    needs_mapping: "warning",
    pending_accept: "info",
    failed: "danger",
    accepted: "success",
    ready: "success",
    picked_up: "neutral",
    completed: "neutral",
    rejected: "neutral",
    canceled: "danger",
  };
  return tones[status];
}

export type OrderAction = "accept" | "reject" | "ready" | "picked_up";

/**
 * What a person can do with an order in this state. An order with unmatched items cannot be
 * accepted (the server refuses it); it can still be rejected.
 */
export function orderActions(status: DeliveryOrderStatus): { primary: OrderAction | null; reject: boolean } {
  switch (status) {
    case "pending_accept":
    case "failed":
      return { primary: "accept", reject: true };
    case "needs_mapping":
      return { primary: null, reject: true };
    case "accepted":
      return { primary: "ready", reject: false };
    case "ready":
      return { primary: "picked_up", reject: false };
    default:
      return { primary: null, reject: false };
  }
}
