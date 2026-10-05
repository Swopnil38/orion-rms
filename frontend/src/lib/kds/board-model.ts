import type { Schemas } from "@/lib/api/client";

/**
 * Pure KDS board logic (KDS-02..05): ticket aging, optimistic overlays of queued kitchen writes,
 * merging server ticket bodies, and the all-day counts. No React, so it is unit-tested directly.
 */

export type Ticket = Schemas["Ticket"];
export type TicketItem = Schemas["TicketItem"];
export type Station = Schemas["Station"];

export type AgingLevel = "fresh" | "aging" | "late" | "overdue";

/** A queued kitchen write, recovered from an outbox entry's URL. */
export type KitchenOp =
  | { kind: "start"; ticketId: string }
  | { kind: "bumpTicket"; ticketId: string }
  | { kind: "bumpItem"; itemId: string }
  | { kind: "ackAllergy"; itemId: string }
  | { kind: "recall"; stationId: string };

const OP_PATTERNS: [RegExp, (id: string) => KitchenOp][] = [
  [/\/kitchen\/tickets\/([^/]+)\/start$/, (id) => ({ kind: "start", ticketId: id })],
  [/\/kitchen\/tickets\/([^/]+)\/bump$/, (id) => ({ kind: "bumpTicket", ticketId: id })],
  [/\/kitchen\/ticket-items\/([^/]+)\/bump$/, (id) => ({ kind: "bumpItem", itemId: id })],
  [/\/kitchen\/ticket-items\/([^/]+)\/acknowledge-allergy$/, (id) => ({ kind: "ackAllergy", itemId: id })],
  [/\/kitchen\/stations\/([^/]+)\/recall$/, (id) => ({ kind: "recall", stationId: id })],
];

export function parseKitchenOp(url: string): KitchenOp | null {
  for (const [pattern, build] of OP_PATTERNS) {
    const match = pattern.exec(url);
    if (match?.[1]) return build(match[1]);
  }
  return null;
}

/** Ticket age in whole seconds, using the server clock (``offsetMs`` = server − device). */
export function ticketAgeSeconds(ticket: Pick<Ticket, "fired_at" | "done_at">, nowMs: number, offsetMs = 0): number {
  const end = ticket.done_at ? Date.parse(ticket.done_at) : nowMs + offsetMs;
  return Math.max(0, Math.floor((end - Date.parse(ticket.fired_at)) / 1000));
}

/** KDS-03: green → amber → orange → red by the station's thresholds (seconds). */
export function agingLevel(
  ageSeconds: number,
  station: Pick<Station, "amber_after" | "orange_after" | "red_after">,
): AgingLevel {
  if (ageSeconds >= station.red_after) return "overdue";
  if (ageSeconds >= station.orange_after) return "late";
  if (ageSeconds >= station.amber_after) return "aging";
  return "fresh";
}

/** "4:07", or "1:02:07" past an hour. */
export function formatElapsed(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const hours = Math.floor(s / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  const seconds = String(s % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${seconds}` : `${minutes}:${seconds}`;
}

const isLive = (item: TicketItem) => item.status !== "voided";
const isPending = (item: TicketItem) => item.status === "pending";

/** Pending items whose allergy has not been acknowledged yet (KDS-04 blocks their bump). */
export function unacknowledgedAllergies(ticket: Ticket): TicketItem[] {
  return ticket.items.filter((i) => isPending(i) && i.allergy && !i.allergy_acknowledged);
}

export function needsAcknowledgement(item: TicketItem): boolean {
  return isPending(item) && Boolean(item.allergy) && !item.allergy_acknowledged;
}

function finishIfDone(ticket: Ticket): Ticket {
  const live = ticket.items.filter(isLive);
  if (live.length > 0 && live.every((i) => i.status === "done")) return { ...ticket, status: "done" };
  return ticket.status === "new" ? { ...ticket, status: "in_progress" } : ticket;
}

function applyOp(tickets: Ticket[], op: KitchenOp): Ticket[] {
  switch (op.kind) {
    case "start":
      return tickets.map((t) => (t.id === op.ticketId && t.status === "new" ? { ...t, status: "in_progress" } : t));
    case "bumpTicket":
      return tickets.map((t) =>
        t.id === op.ticketId && unacknowledgedAllergies(t).length === 0
          ? { ...t, status: "done", items: t.items.map((i) => (isPending(i) ? { ...i, status: "done" } : i)) }
          : t,
      );
    case "bumpItem":
      return tickets.map((t) => {
        const item = t.items.find((i) => i.id === op.itemId);
        if (!item || !isPending(item) || needsAcknowledgement(item)) return t;
        return finishIfDone({
          ...t,
          items: t.items.map((i) => (i.id === op.itemId ? { ...i, status: "done" } : i)),
        });
      });
    case "ackAllergy":
      return tickets.map((t) =>
        t.items.some((i) => i.id === op.itemId)
          ? { ...t, items: t.items.map((i) => (i.id === op.itemId ? { ...i, allergy_acknowledged: true } : i)) }
          : t,
      );
    case "recall":
      return tickets; // which ticket comes back is only known once the server answers
  }
}

/**
 * The board as the cook should see it: the server's open tickets with every queued (not yet
 * synced) kitchen write applied in order, done tickets removed at once (no layout animation).
 */
export function applyKitchenOps(tickets: Ticket[], ops: KitchenOp[]): Ticket[] {
  const result = ops.reduce(applyOp, tickets);
  return result.filter((t) => t.status !== "done");
}

function byFireTime(a: Ticket, b: Ticket): number {
  return Date.parse(a.fired_at) - Date.parse(b.fired_at);
}

/** Puts a ticket body from the server into the open-ticket list: replaced, inserted, or (done)
 * removed; ignores bodies older than what is shown (``version``). */
export function mergeTicket(tickets: Ticket[], ticket: Ticket): Ticket[] {
  const existing = tickets.find((t) => t.id === ticket.id);
  if (existing && existing.version > ticket.version) return tickets;
  const others = tickets.filter((t) => t.id !== ticket.id);
  if (ticket.status === "done") return others;
  return [...others, ticket].sort(byFireTime);
}

export interface AllDayRow {
  name: string;
  quantity: number;
}

/** KDS-05 "all day": how many of each item are still to make across the open tickets. */
export function allDayCounts(tickets: Ticket[]): AllDayRow[] {
  const totals = new Map<string, number>();
  for (const ticket of tickets) {
    for (const item of ticket.items) {
      if (isPending(item)) totals.set(item.name, (totals.get(item.name) ?? 0) + item.quantity);
    }
  }
  return [...totals.entries()]
    .map(([name, quantity]) => ({ name, quantity }))
    .sort((a, b) => b.quantity - a.quantity || a.name.localeCompare(b.name));
}

export interface CourseGroup {
  course: string;
  items: TicketItem[];
}

/** Items split by course, in the order the server sent them (course separators on the ticket). */
export function groupByCourse(items: TicketItem[]): CourseGroup[] {
  const groups: CourseGroup[] = [];
  for (const item of items) {
    const last = groups[groups.length - 1];
    if (last && last.course === item.course) last.items.push(item);
    else groups.push({ course: item.course, items: [item] });
  }
  return groups;
}

/** Modifiers that change the dish ("NO ONION", "without cheese") are shown in warning text. */
export function changesDish(modifier: string): boolean {
  return /^\s*(no|without|hold|sub|substitute|swap|allergy)\b/i.test(modifier);
}
