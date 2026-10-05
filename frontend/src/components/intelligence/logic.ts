import type { NoShowRisk, Recommendation } from "@/lib/api/intelligence";

export interface EvidenceRow {
  /** Dotted path, stable for React keys and tests. */
  path: string;
  /** Readable label: "server_rate_bp" becomes "Server rate". */
  label: string;
  value: string;
}

const MAX_ROWS = 60;

/** "server_rate_bp" -> "Server rate"; a trailing _id or _bp says nothing to a manager. */
export function humanizeKey(key: string): string {
  const words = key
    .replace(/_(bp|id|ids)$/, "")
    .split("_")
    .filter(Boolean)
    .join(" ");
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : key;
}

function scalar(key: string, value: string | number | boolean): string {
  if (typeof value === "number" && key.endsWith("_bp")) return `${(value / 100).toFixed(1)}%`;
  if (typeof value === "boolean") return value ? "yes" : "no";
  return String(value);
}

/**
 * Turns a recommendation's evidence (free-form JSON from the rule) into rows a person can read.
 * Nothing is hidden: nested objects become dotted rows, lists of scalars are joined, and a long
 * list of objects is shown as one row per element up to a cap so the card stays a card.
 */
export function flattenEvidence(evidence: unknown): EvidenceRow[] {
  const rows: EvidenceRow[] = [];
  const walk = (value: unknown, path: string, key: string) => {
    if (rows.length >= MAX_ROWS || value === null || value === undefined) return;
    if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
      rows.push({ path, label: humanizeKey(key), value: scalar(key, value) });
    } else if (Array.isArray(value)) {
      if (value.every((v) => ["string", "number", "boolean"].includes(typeof v))) {
        if (value.length) rows.push({ path, label: humanizeKey(key), value: value.map(String).join(", ") });
      } else {
        value.forEach((v, i) => walk(v, `${path}.${i}`, `${key} ${i + 1}`));
      }
    } else if (typeof value === "object") {
      for (const [k, v] of sortedEntries(value as Record<string, unknown>)) walk(v, `${path}.${k}`, k);
    }
  };
  if (evidence && typeof evidence === "object" && !Array.isArray(evidence)) {
    for (const [k, v] of sortedEntries(evidence as Record<string, unknown>)) walk(v, k, k);
  }
  return rows;
}

const isLeaf = (v: unknown) =>
  v === null || typeof v !== "object" || (Array.isArray(v) && v.every((x) => typeof x !== "object"));

/** Plain values first, nested detail after, so the headline numbers are never pushed off by a long list. */
function sortedEntries(record: Record<string, unknown>): [string, unknown][] {
  const entries = Object.entries(record);
  return [...entries.filter(([, v]) => isLeaf(v)), ...entries.filter(([, v]) => !isLeaf(v))];
}

export type Tone = "neutral" | "success" | "warning" | "danger" | "info" | "ai";

export function severityTone(severity: string): Tone {
  return severity === "critical" ? "danger" : severity === "warning" ? "warning" : "info";
}

export function riskTone(level: NoShowRisk["level"]): Tone {
  return level === "high" ? "danger" : level === "medium" ? "warning" : "neutral";
}

/** Snooze choices as hours; the server needs a future timestamp. */
export const SNOOZE_HOURS = [1, 4, 24] as const;

export function snoozeUntil(now: Date, hours: number): string {
  return new Date(now.getTime() + hours * 3_600_000).toISOString();
}

/** What a viewer can still do with a recommendation. */
export function cardActions(rec: Pick<Recommendation, "status" | "actionable">): {
  approve: boolean;
  snooze: boolean;
  dismiss: boolean;
} {
  const live = rec.status === "open" || rec.status === "snoozed";
  return { approve: live && rec.actionable, snooze: rec.status === "open", dismiss: live };
}

export interface PoLine {
  ingredient_id: string;
  ingredient_name: string;
  purchase_unit_id: string | null;
  unit_name: string;
  quantity: string;
  unit_price: number;
  why: string;
}

export interface PoPayload {
  supplier_id: string;
  lines: PoLine[];
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;

/** Narrows the untyped payload of an `atlas.purchase_order`; null when it is not that shape. */
export function parsePoPayload(payload: unknown): PoPayload | null {
  if (!isRecord(payload) || typeof payload.supplier_id !== "string" || !Array.isArray(payload.lines)) return null;
  const lines: PoLine[] = [];
  for (const raw of payload.lines) {
    if (!isRecord(raw) || typeof raw.ingredient_id !== "string") return null;
    lines.push({
      ingredient_id: raw.ingredient_id,
      ingredient_name: String(raw.ingredient_name ?? ""),
      purchase_unit_id: typeof raw.purchase_unit_id === "string" ? raw.purchase_unit_id : null,
      unit_name: String(raw.unit_name ?? ""),
      quantity: String(raw.quantity ?? "0"),
      unit_price: Number(raw.unit_price ?? 0),
      why: String(raw.why ?? ""),
    });
  }
  return { supplier_id: payload.supplier_id, lines };
}

/** A quantity the buyer typed: a non-negative decimal, or null when it is not one. */
export function parseQuantity(text: string): number | null {
  const trimmed = text.trim();
  if (!/^\d+(\.\d{1,3})?$/.test(trimmed)) return null;
  return Number(trimmed);
}

/** Order total in minor units: each line rounds half up, like the server does. */
export function poTotal(lines: readonly Pick<PoLine, "quantity" | "unit_price">[]): number {
  return lines.reduce((sum, l) => sum + Math.round((parseQuantity(l.quantity) ?? 0) * l.unit_price), 0);
}

export interface DraftShift {
  user_id: number | null;
  user_name: string;
  role: string;
  starts_at: string;
  ends_at: string;
  daypart: string;
  why_open: string;
}

/** Narrows the payload of a `vanguard.draft_schedule`. */
export function parseDraftSchedule(payload: unknown): { week_start: string; shifts: DraftShift[] } | null {
  if (!isRecord(payload) || typeof payload.week_start !== "string" || !Array.isArray(payload.shifts)) return null;
  const shifts: DraftShift[] = [];
  for (const raw of payload.shifts) {
    if (!isRecord(raw) || typeof raw.starts_at !== "string" || typeof raw.ends_at !== "string") return null;
    shifts.push({
      user_id: typeof raw.user_id === "number" ? raw.user_id : null,
      user_name: String(raw.user_name ?? ""),
      role: String(raw.role ?? ""),
      starts_at: raw.starts_at,
      ends_at: raw.ends_at,
      daypart: String(raw.daypart ?? ""),
      why_open: String(raw.why_open ?? ""),
    });
  }
  return { week_start: payload.week_start, shifts };
}

// --- AI-ATLAS forecast -------------------------------------------------------------------------

export interface ForecastDrivers {
  method: string;
  /** The same-weekday dates the estimate is built from. */
  days: string[];
  holiday: string | null;
  holidayFactor: number;
  weather: { tempMaxC: string | null; rainPercent: number | null } | null;
  weatherFactor: number;
  weatherReasons: string[];
  /** Holiday and weather together, applied to the weekday baseline. */
  factor: number;
}

const num = (v: unknown, fallback = 1): number => {
  const n = typeof v === "string" || typeof v === "number" ? Number(v) : NaN;
  return Number.isFinite(n) ? n : fallback;
};

/** Narrows the forecast's `inputs` (stored by the model) into the drivers a manager can read. */
export function parseDrivers(inputs: unknown): ForecastDrivers | null {
  if (!isRecord(inputs) || !Array.isArray(inputs.days)) return null;
  const weather = isRecord(inputs.weather) ? inputs.weather : null;
  return {
    method: String(inputs.method ?? ""),
    days: inputs.days.map(String),
    holiday: typeof inputs.holiday === "string" ? inputs.holiday : null,
    holidayFactor: num(inputs.holiday_factor),
    weather: weather
      ? {
          tempMaxC: weather.temp_max_c == null ? null : String(weather.temp_max_c),
          rainPercent: weather.precipitation_probability == null ? null : num(weather.precipitation_probability, 0),
        }
      : null,
    weatherFactor: num(inputs.weather_factor),
    weatherReasons: Array.isArray(inputs.weather_reasons) ? inputs.weather_reasons.map(String) : [],
    factor: num(inputs.factor),
  };
}

/** A factor as a signed whole percent: 1.1 -> "+10%", 0.95 -> "-5%", 1 -> null (no change). */
export function factorText(factor: number): string | null {
  const pct = Math.round((factor - 1) * 100);
  if (pct === 0) return null;
  return `${pct > 0 ? "+" : "-"}${Math.abs(pct)}%`;
}

export interface BandLayout {
  /** Left edge and width of the band, then the value marker, all in percent of the track. */
  bandLeft: number;
  bandWidth: number;
  marker: number;
}

/** Positions an estimate's band and expected value on a 0..max track, clamped to the track. */
export function bandLayout(value: number, lower: number, upper: number, max: number): BandLayout {
  const pct = (n: number) => (max > 0 ? Math.min(100, Math.max(0, (n / max) * 100)) : 0);
  const left = pct(lower);
  return { bandLeft: left, bandWidth: Math.max(0, pct(upper) - left), marker: pct(value) };
}

// --- AI-SAGE and AI-PULSE previews -------------------------------------------------------------

export interface PricePayload {
  item_id: string;
  current_price: number;
  new_price: number;
}

/** Narrows the payload of a `sage.price_change`. */
export function parsePricePayload(payload: unknown): PricePayload | null {
  if (!isRecord(payload) || typeof payload.item_id !== "string") return null;
  const { current_price: current, new_price: next } = payload;
  if (!Number.isInteger(current) || !Number.isInteger(next)) return null;
  return { item_id: payload.item_id, current_price: Number(current), new_price: Number(next) };
}

/** The server's cap on a suggested price rise, in basis points (MNU-06). */
export const MAX_RISE_BP = 800;

/** The only prices the server accepts: above today's price, at most 8% higher. */
export function priceBounds(current: number): { low: number; high: number } {
  return { low: current + 1, high: current + Math.floor((current * MAX_RISE_BP) / 10_000) };
}

/** True when a typed price (minor units) is inside the allowed range. */
export function priceInBounds(current: number, price: number | null): boolean {
  if (price === null) return false;
  const { low, high } = priceBounds(current);
  return price >= low && price <= high;
}

/** Price rise in basis points, rounded down, for display next to the new price. */
export function riseBp(current: number, next: number): number {
  return current > 0 ? Math.floor(((next - current) * 10_000) / current) : 0;
}

export interface DescriptionPayload {
  item_id: string;
  description: string;
}

export function parseDescriptionPayload(payload: unknown): DescriptionPayload | null {
  if (!isRecord(payload) || typeof payload.item_id !== "string" || typeof payload.description !== "string") return null;
  return { item_id: payload.item_id, description: payload.description };
}

export interface WinbackPayload {
  name: string;
  segment_name: string;
  channel: string;
  subject: string;
  body: string;
}

export function parseWinbackPayload(payload: unknown): WinbackPayload | null {
  if (!isRecord(payload) || typeof payload.body !== "string" || typeof payload.channel !== "string") return null;
  return {
    name: String(payload.name ?? ""),
    segment_name: String(payload.segment_name ?? ""),
    channel: payload.channel,
    subject: String(payload.subject ?? ""),
    body: payload.body,
  };
}
