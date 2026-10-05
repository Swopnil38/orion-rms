/**
 * POS offline overlay (POS-09, Architecture §7.2).
 *
 * POS writes go through the outbox (lib/offline/outbox). Instead of patching query caches by hand,
 * every screen shows "last server state + the writes still waiting in the outbox", computed here
 * as a pure function. When an entry syncs it leaves the outbox and the server state already
 * contains it, so nothing is applied twice; replays are safe because every check, item and cash
 * payment carries a client UUID the server deduplicates on.
 */
import { describePicks, type ModifierPick } from "@/components/pos/modifiers";
import { price } from "@/components/pos/pricing";
import type { OutboxEntry } from "@/lib/offline/outbox";

import type { Schemas } from "./client";

export type Check = Schemas["Check"];
export type CheckSummary = Schemas["CheckSummary"];
export type OrderItem = Schemas["OrderItem"];
export type Catalog = Schemas["Catalog"];
export type OrderSettings = Schemas["OrderSettings"];

export const ACTIVE_STATUSES = new Set(["unsent", "held", "sent"]);

// --- URLs the POS queues -----------------------------------------------------------------------

const base = (locationId: string) => `/api/v1/locations/${locationId}`;

export const posUrls = {
  checks: (loc: string) => `${base(loc)}/checks`,
  check: (loc: string, check: string) => `${base(loc)}/checks/${check}`,
  items: (loc: string, check: string) => `${base(loc)}/checks/${check}/items`,
  item: (loc: string, check: string, item: string) => `${base(loc)}/checks/${check}/items/${item}`,
  voidItem: (loc: string, check: string, item: string) => `${base(loc)}/checks/${check}/items/${item}/void`,
  send: (loc: string, check: string) => `${base(loc)}/checks/${check}/send`,
  courses: (loc: string, check: string) => `${base(loc)}/checks/${check}/courses`,
  actions: (loc: string, check: string) => `${base(loc)}/checks/${check}/actions`,
  payments: (loc: string, check: string) => `${base(loc)}/checks/${check}/payments`,
};

type Op =
  | { kind: "open"; checkId: string }
  | { kind: "update"; checkId: string }
  | { kind: "items"; checkId: string }
  | { kind: "item"; checkId: string; itemId: string }
  | { kind: "void"; checkId: string; itemId: string }
  | { kind: "send" | "courses" | "actions" | "payments"; checkId: string };

const UUID = "[0-9a-f-]{36}";
const PATTERNS: [RegExp, (m: RegExpMatchArray, body: Record<string, unknown>) => Op][] = [
  [new RegExp(`/checks$`), (_m, body) => ({ kind: "open", checkId: String(body.id ?? "") })],
  [new RegExp(`/checks/(${UUID})$`), (m) => ({ kind: "update", checkId: m[1]! })],
  [new RegExp(`/checks/(${UUID})/items$`), (m) => ({ kind: "items", checkId: m[1]! })],
  [new RegExp(`/checks/(${UUID})/items/(${UUID})$`), (m) => ({ kind: "item", checkId: m[1]!, itemId: m[2]! })],
  [new RegExp(`/checks/(${UUID})/items/(${UUID})/void$`), (m) => ({ kind: "void", checkId: m[1]!, itemId: m[2]! })],
  [new RegExp(`/checks/(${UUID})/(send|courses|actions|payments)$`), (m) => ({ kind: m[2] as "send", checkId: m[1]! })],
];

export function parseEntry(entry: Pick<OutboxEntry, "url" | "body">): Op | null {
  const body = (entry.body ?? {}) as Record<string, unknown>;
  for (const [pattern, build] of PATTERNS) {
    const m = entry.url.match(pattern);
    if (m) return build(m, body);
  }
  return null;
}

/** The check id an outbox entry belongs to (its group), or null. */
export function entryCheckId(entry: Pick<OutboxEntry, "url" | "body">): string | null {
  return parseEntry(entry)?.checkId || null;
}

// --- Overlay -----------------------------------------------------------------------------------

export interface OverlayContext {
  currency: string;
  catalog?: Catalog;
  settings?: OrderSettings;
  user: { id: string; name: string } | null;
  pricesIncludeTax: boolean;
}

export interface PendingPayment {
  id: string;
  tender: string;
  amount: number;
  tip: number;
  tendered: number;
}

export interface OverlaidCheck {
  check: Check;
  /** True when totals were estimated on this device and will be confirmed by the server. */
  estimated: boolean;
  /** True when some writes for this check are still waiting in the outbox. */
  syncing: boolean;
  pendingPayments: PendingPayment[];
  /** Item ids still waiting to reach the server. */
  pendingItemIds: Set<string>;
}

const money = (amount: number, currency: string) => ({ amount, currency });

function emptyCheck(id: string, body: Record<string, unknown>, ctx: OverlayContext): Check {
  const zero = money(0, ctx.currency);
  const now = new Date().toISOString();
  return {
    id,
    number: 0,
    business_day: now.slice(0, 10),
    mode: String(body.mode ?? "table"),
    status: "open",
    seating_id: (body.seating_id as string | null | undefined) ?? null,
    table_label: String(body.table_label ?? ""),
    server_id: Number(ctx.user?.id ?? 0),
    server_name: ctx.user?.name ?? "",
    guest_id: null,
    covers: Number(body.covers ?? 1),
    opened_at: now,
    printed_at: null,
    closed_at: null,
    total: zero,
    paid_total: zero,
    balance_due: zero,
    version: 0,
    notes: String(body.notes ?? ""),
    prices_include_tax: ctx.pricesIncludeTax,
    subtotal: zero,
    discount_total: zero,
    service_charge_total: zero,
    tax_total: zero,
    tip_total: zero,
    items: [],
    discounts: [],
  };
}

interface ItemLine {
  id?: string;
  item_id: string;
  quantity?: number;
  seat?: number;
  course?: string;
  modifiers?: ModifierPick[];
  notes?: string;
  allergy?: string;
}

function newItem(line: ItemLine, ctx: OverlayContext): OrderItem {
  const product = ctx.catalog?.items.find((i) => i.id === line.item_id);
  const mods = describePicks(line.modifiers ?? [], ctx.catalog?.modifier_groups ?? []);
  const modsTotal = mods.reduce((s, m) => s + m.price_delta, 0);
  const zero = money(0, ctx.currency);
  return {
    id: line.id ?? "",
    item_id: line.item_id,
    name: product?.name ?? "",
    seat: line.seat ?? 0,
    quantity: line.quantity ?? 1,
    course: line.course || product?.course || "main",
    station: product?.station ?? "none",
    status: "unsent",
    unit_price: money(product?.price.amount ?? 0, ctx.currency),
    modifiers: mods,
    modifiers_total: money(modsTotal, ctx.currency),
    notes: line.notes ?? "",
    allergy: line.allergy ?? "",
    line_subtotal: zero,
    line_discount: zero,
    line_service_charge: zero,
    line_tax: zero,
    line_total: zero,
    is_comp: false,
    fire_at: null,
    sent_at: null,
    made_at: null,
    voided_at: null,
    void_reason: "",
  };
}

/** Re-price a check on this device with the server's rules (display only, see pricing.ts). */
export function estimate(check: Check, ctx: OverlayContext): Check {
  const active = check.items.filter((i) => ACTIVE_STATUSES.has(i.status));
  const rate = (itemId: string) => ctx.catalog?.items.find((c) => c.id === itemId)?.tax_rate_bp ?? 0;
  const s = ctx.settings;
  const gratuity =
    s && s.auto_gratuity_party_size && check.covers >= s.auto_gratuity_party_size ? s.auto_gratuity_bp : 0;
  const activeIds = new Set(active.map((i) => i.id));
  const discounts = check.discounts.filter((d) => d.order_item_id === null || activeIds.has(d.order_item_id));
  const result = price(
    active.map((i) => ({
      key: i.id,
      gross: (i.unit_price.amount + i.modifiers_total.amount) * i.quantity,
      taxRateBp: rate(i.item_id),
    })),
    discounts.map((d) => ({ kind: d.kind, value: d.value, lineKey: d.order_item_id, comp: d.is_comp })),
    {
      pricesIncludeTax: check.prices_include_tax,
      serviceChargeBp: gratuity,
      serviceChargeTaxable: s?.service_charge_taxable ?? false,
    },
  );
  const c = ctx.currency;
  const items = check.items.map((i) => {
    const line = result.lines[i.id];
    if (!line) return i;
    return {
      ...i,
      line_subtotal: money(line.gross, c),
      line_discount: money(line.discount, c),
      line_service_charge: money(line.serviceCharge, c),
      line_tax: money(line.tax, c),
      line_total: money(line.total, c),
    };
  });
  const discountAmounts = new Map(discounts.map((d, idx) => [d.id, result.discountAmounts[idx] ?? 0]));
  return {
    ...check,
    items,
    discounts: check.discounts.map((d) =>
      discountAmounts.has(d.id) ? { ...d, amount: money(discountAmounts.get(d.id)!, c) } : d,
    ),
    subtotal: money(result.subtotal, c),
    discount_total: money(result.discountTotal, c),
    service_charge_total: money(result.serviceChargeTotal, c),
    tax_total: money(result.taxTotal, c),
    total: money(result.total, c),
    balance_due: money(result.total - check.paid_total.amount, c),
  };
}

/**
 * The check as the server will see it once these outbox entries sync. ``base`` is the last
 * server copy (undefined for a check opened offline). Entries for other checks are ignored.
 */
export function overlayCheck(
  checkId: string,
  base: Check | undefined,
  entries: OutboxEntry[],
  ctx: OverlayContext,
): OverlaidCheck | null {
  let check = base;
  let reprice = false;
  const pendingPayments: PendingPayment[] = [];
  const pendingItemIds = new Set<string>();
  const mine = entries.filter((e) => entryCheckId(e) === checkId);

  for (const entry of mine) {
    const op = parseEntry(entry);
    const body = (entry.body ?? {}) as Record<string, unknown>;
    if (!op) continue;
    if (op.kind === "open") {
      check ??= emptyCheck(checkId, body, ctx);
      continue;
    }
    if (!check) continue;
    switch (op.kind) {
      case "update": {
        check = { ...check, ...pick(body, ["covers", "table_label", "notes"]) };
        reprice = true;
        break;
      }
      case "items": {
        const lines = (body.items as ItemLine[] | undefined) ?? [];
        const known = new Set(check.items.map((i) => i.id));
        const added = lines.filter((l) => !l.id || !known.has(l.id)).map((l) => newItem(l, ctx));
        added.forEach((i) => pendingItemIds.add(i.id));
        let items = [...check.items, ...added];
        if (body.send) items = items.map(sendIfUnsent);
        check = { ...check, items };
        reprice = true;
        break;
      }
      case "item": {
        check = {
          ...check,
          items: check.items.map((i) =>
            i.id === op.itemId ? { ...i, ...pick(body, ["quantity", "seat", "course", "notes", "allergy"]) } : i,
          ),
        };
        reprice = true;
        break;
      }
      case "void": {
        check = {
          ...check,
          items: check.items.map((i) =>
            i.id === op.itemId && (i.status === "unsent" || i.status === "held") ? { ...i, status: "removed" } : i,
          ),
        };
        reprice = true;
        break;
      }
      case "send": {
        const ids = body.item_ids as string[] | undefined;
        check = {
          ...check,
          items: check.items.map((i) =>
            ids
              ? ids.includes(i.id) && (i.status === "unsent" || i.status === "held")
                ? sent(i)
                : i
              : sendIfUnsent(i),
          ),
        };
        break;
      }
      case "courses": {
        const course = String(body.course ?? "");
        const fire = body.action === "fire";
        check = {
          ...check,
          items: check.items.map((i) =>
            i.course === course && (i.status === "unsent" || i.status === "held")
              ? fire
                ? sent(i)
                : { ...i, status: "held", fire_at: (body.fire_at as string | null | undefined) ?? null }
              : i,
          ),
        };
        break;
      }
      case "payments": {
        const amount = moneyAmount(body.amount);
        const tip = moneyAmount(body.tip);
        pendingPayments.push({
          id: String(body.id ?? entry.id),
          tender: String(body.tender ?? "cash"),
          amount,
          tip,
          tendered: moneyAmount(body.tendered),
        });
        break;
      }
      case "actions": {
        if (body.action === "close") {
          check = {
            ...check,
            status: "closed",
            closed_at: new Date(entry.createdAt).toISOString(),
            items: check.mode === "counter" ? check.items.map(sendIfUnsent) : check.items,
          };
        } else if (body.action === "void") {
          check = { ...check, status: "voided", closed_at: new Date(entry.createdAt).toISOString() };
        } else if (body.action === "print") {
          check = { ...check, printed_at: new Date(entry.createdAt).toISOString() };
        }
        break;
      }
    }
  }
  if (!check) return null;
  if (reprice) check = estimate(check, ctx);
  if (pendingPayments.length) {
    const paid = pendingPayments.reduce((s, p) => s + p.amount, 0);
    const tips = pendingPayments.reduce((s, p) => s + p.tip, 0);
    const c = ctx.currency;
    check = {
      ...check,
      paid_total: money(check.paid_total.amount + paid, c),
      tip_total: money(check.tip_total.amount + tips, c),
      balance_due: money(check.total.amount - check.paid_total.amount - paid, c),
    };
  }
  return {
    check,
    estimated: reprice,
    syncing: mine.length > 0,
    pendingPayments,
    pendingItemIds,
  };
}

function sent(i: OrderItem): OrderItem {
  return { ...i, status: "sent", sent_at: i.sent_at ?? new Date().toISOString(), fire_at: null };
}

function sendIfUnsent(i: OrderItem): OrderItem {
  return i.status === "unsent" ? sent(i) : i;
}

function moneyAmount(value: unknown): number {
  if (typeof value === "number") return value;
  if (value && typeof value === "object" && "amount" in value) return Number((value as { amount: unknown }).amount);
  return 0;
}

function pick<T extends Record<string, unknown>>(body: T, keys: string[]): Partial<Check> {
  const out: Record<string, unknown> = {};
  for (const k of keys) if (k in body && body[k] !== undefined) out[k] = body[k];
  return out as Partial<Check>;
}

/** Open checks with offline-opened checks added and offline-closed ones removed. */
export function overlayOpenChecks(
  list: CheckSummary[],
  entries: OutboxEntry[],
  ctx: OverlayContext,
  details: (checkId: string) => Check | undefined,
): (CheckSummary & { syncing?: boolean })[] {
  const ids = new Set<string>();
  const closing = new Set<string>();
  for (const e of entries) {
    const id = entryCheckId(e);
    if (!id) continue;
    ids.add(id);
    const body = (e.body ?? {}) as Record<string, unknown>;
    if (parseEntry(e)?.kind === "actions" && (body.action === "close" || body.action === "void")) closing.add(id);
  }
  const rows: (CheckSummary & { syncing?: boolean })[] = list.map((c) => ({ ...c }));
  for (const id of ids) {
    const existing = rows.findIndex((r) => r.id === id);
    const overlaid = overlayCheck(id, details(id), entries, ctx);
    if (!overlaid) continue;
    const summary = { ...toSummary(overlaid.check), syncing: true };
    if (existing >= 0) rows[existing] = { ...rows[existing]!, ...summary };
    else rows.push(summary);
  }
  return rows.filter((r) => r.status === "open" && !closing.has(r.id));
}

function toSummary(check: Check): CheckSummary {
  return {
    id: check.id,
    number: check.number,
    business_day: check.business_day,
    mode: check.mode,
    status: check.status,
    seating_id: check.seating_id,
    table_label: check.table_label,
    server_id: check.server_id,
    server_name: check.server_name,
    guest_id: check.guest_id,
    covers: check.covers,
    opened_at: check.opened_at,
    printed_at: check.printed_at,
    closed_at: check.closed_at,
    total: check.total,
    paid_total: check.paid_total,
    balance_due: check.balance_due,
    version: check.version,
  };
}
