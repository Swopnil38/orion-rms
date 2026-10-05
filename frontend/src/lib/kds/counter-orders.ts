import type { Schemas } from "@/lib/api/client";
import type { OutboxEntry } from "@/lib/offline/outbox";

/** The expo "call the number" list (J-02): counter orders preparing and ready to call. */

export type CounterOrder = Schemas["CounterOrder"];
export type CounterOrders = Schemas["CounterOrders"];

const COLLECT = /\/kitchen\/counter-orders\/([^/]+)\/collect$/;

/** Orders whose "collected" tap is still waiting in the outbox, so they leave the screen at once. */
export function pendingCollected(entries: Pick<OutboxEntry, "url">[]): Set<string> {
  const ids = new Set<string>();
  for (const entry of entries) {
    const id = COLLECT.exec(entry.url)?.[1];
    if (id) ids.add(id);
  }
  return ids;
}

/** The server list minus orders already tapped as collected on this screen. */
export function visibleOrders(data: CounterOrders | undefined, collected: Set<string>) {
  const keep = (o: CounterOrder) => !collected.has(o.check_id);
  return { preparing: (data?.preparing ?? []).filter(keep), ready: (data?.ready ?? []).filter(keep) };
}

/** Order numbers that are ready now but were not in the previous list (announce these). */
export function newlyReady(previous: ReadonlySet<string> | null, ready: readonly CounterOrder[]): CounterOrder[] {
  if (previous === null) return [];
  return ready.filter((o) => !previous.has(o.check_id));
}

/** "2× Fries, Soda": what is in the bag, for the person handing it over. */
export function itemsSummary(order: Pick<CounterOrder, "items">): string {
  return order.items.map((i) => (i.quantity > 1 ? `${i.quantity}× ${i.name}` : i.name)).join(", ");
}

/** Seconds a ready order has waited, by the server clock (``offsetMs`` = server − device). */
export function waitingSeconds(
  order: Pick<CounterOrder, "ready_at" | "fired_at">,
  nowMs: number,
  offsetMs = 0,
): number {
  const since = Date.parse(order.ready_at ?? order.fired_at);
  return Math.max(0, Math.floor((nowMs + offsetMs - since) / 1000));
}
