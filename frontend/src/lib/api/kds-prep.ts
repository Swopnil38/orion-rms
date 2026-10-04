"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";

import { enqueue, onSynced, useOutbox, type OutboxEntry } from "@/lib/offline/outbox";

import { api, unwrap, type Schemas } from "./client";

/** Kitchen-side prep list, waste log (KDS-06) and 86 (MNU-05 from the KDS). */

export type PrepTask = Schemas["PrepTask"];
export type WasteEntry = Schemas["Waste"];
export type WasteWrite = Schemas["WasteWriteRequest"];
export type WasteReason = Schemas["ReasonEnum"];
export type MenuItem = Schemas["Item"];

export const WASTE_REASONS: readonly WasteReason[] = ["overproduction", "spoiled", "dropped", "returned"];

export const kdsPrepKeys = {
  all: (locationId: string) => ["locations", locationId, "kds-prep"] as const,
  prep: (locationId: string) => ["locations", locationId, "kds-prep", "prep-tasks"] as const,
  waste: (locationId: string) => ["locations", locationId, "kds-prep", "waste"] as const,
  items: (locationId: string) => ["locations", locationId, "kds-prep", "menu-items"] as const,
};

/** Outbox group for this location's prep, waste and 86 writes. */
export const kdsPrepGroup = (locationId: string) => `kds-prep:${locationId}`;

const PREP_DONE = /\/inventory\/prep-tasks\/([^/]+)$/;
const EIGHTY_SIX = /\/menu\/items\/([^/]+)\/eighty-six$/;
const WASTE = /\/inventory\/waste$/;

function readBool(body: unknown, key: string): boolean | null {
  if (typeof body !== "object" || body === null) return null;
  const value = (body as Record<string, unknown>)[key];
  return typeof value === "boolean" ? value : null;
}

/** Queued prep check-offs and 86 changes (id → value), and queued waste entries, so the
 * screen shows them at once even while offline. */
export function pendingPrepState(entries: OutboxEntry[]) {
  const prepDone = new Map<string, boolean>();
  const eightySix = new Map<string, boolean>();
  const waste: { id: string; body: WasteWrite }[] = [];
  for (const entry of entries) {
    const prep = PREP_DONE.exec(entry.url);
    const done = readBool(entry.body, "done");
    if (prep?.[1] && done !== null) prepDone.set(prep[1], done);
    const item = EIGHTY_SIX.exec(entry.url);
    const is86 = readBool(entry.body, "is_86d");
    if (item?.[1] && is86 !== null) eightySix.set(item[1], is86);
    if (WASTE.test(entry.url)) waste.push({ id: entry.id, body: entry.body as WasteWrite });
  }
  return { prepDone, eightySix, waste };
}

function usePendingPrep(locationId: string) {
  const { entries } = useOutbox(kdsPrepGroup(locationId));
  return useMemo(() => pendingPrepState(entries), [entries]);
}

/** Today's prep list (business day per the location cutoff), with queued check-offs applied. */
export function usePrepTasks(locationId: string) {
  const query = useQuery({
    queryKey: kdsPrepKeys.prep(locationId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/prep-tasks", {
          params: { path: { location_id: locationId } },
        }),
      ),
  });
  const { prepDone } = usePendingPrep(locationId);
  const tasks = useMemo(
    () =>
      (query.data ?? []).map((task) => {
        const done = prepDone.get(task.id);
        if (done === undefined) return { task, syncing: false };
        return { task: { ...task, done_at: done ? (task.done_at ?? new Date().toISOString()) : null }, syncing: true };
      }),
    [query.data, prepDone],
  );
  return { ...query, tasks };
}

/** Menu items with their 86 state at this location, with queued 86 changes applied. */
export function useMenuItems(locationId: string) {
  const query = useQuery({
    queryKey: kdsPrepKeys.items(locationId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/menu/items", {
          params: { path: { location_id: locationId } },
        }),
      ),
    staleTime: 60_000,
  });
  const { eightySix } = usePendingPrep(locationId);
  const items = useMemo(
    () =>
      (query.data ?? [])
        .filter((item) => item.is_active)
        .map((item) => {
          const pending = eightySix.get(item.id);
          return { item: pending === undefined ? item : { ...item, is_86d: pending }, syncing: pending !== undefined };
        })
        .sort((a, b) => a.item.name.localeCompare(b.item.name)),
    [query.data, eightySix],
  );
  return { ...query, items };
}

/** Ingredients (needs inventory.view; a device-only KDS wastes menu items and prep ingredients). */
export function useIngredients(locationId: string, enabled: boolean) {
  return useQuery({
    queryKey: [...kdsPrepKeys.all(locationId), "ingredients"],
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/ingredients", {
          params: { path: { location_id: locationId } },
        }),
      ),
    enabled,
    staleTime: 5 * 60_000,
  });
}

/** Recent waste entries (needs inventory.view; a device-only KDS sees what it logged). */
export function useWasteLog(locationId: string, enabled: boolean) {
  const query = useQuery({
    queryKey: kdsPrepKeys.waste(locationId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/inventory/waste", {
          params: { path: { location_id: locationId } },
        }),
      ),
    enabled,
  });
  const { waste } = usePendingPrep(locationId);
  return { ...query, pendingWaste: waste };
}

/** Refresh prep, waste and menu lists when a queued write here is accepted. */
export function useKdsPrepSync(locationId: string, onWasteLogged?: (entry: WasteEntry) => void) {
  const queryClient = useQueryClient();
  useEffect(
    () =>
      onSynced((entry, result) => {
        if (entry.group !== kdsPrepGroup(locationId)) return;
        if (WASTE.test(entry.url) && result && typeof result === "object") onWasteLogged?.(result as WasteEntry);
        void queryClient.invalidateQueries({ queryKey: kdsPrepKeys.all(locationId) });
      }),
    [queryClient, locationId, onWasteLogged],
  );
}

const base = (locationId: string) => `/api/v1/locations/${locationId}`;

export const kdsPrepActions = {
  setPrepDone: (locationId: string, taskId: string, done: boolean, label: string) =>
    enqueue({
      method: "PATCH",
      url: `${base(locationId)}/inventory/prep-tasks/${taskId}`,
      body: { done },
      label,
      group: kdsPrepGroup(locationId),
    }),
  logWaste: (locationId: string, body: WasteWrite, label: string) =>
    enqueue({
      method: "POST",
      url: `${base(locationId)}/inventory/waste`,
      body,
      label,
      group: kdsPrepGroup(locationId),
    }),
  setEightySix: (locationId: string, itemId: string, is86d: boolean, label: string) =>
    enqueue({
      method: "PUT",
      url: `${base(locationId)}/menu/items/${itemId}/eighty-six`,
      body: { is_86d: is86d },
      label,
      group: kdsPrepGroup(locationId),
    }),
};

/** A waste quantity the server will accept: positive, at most 4 decimal places. */
export function parseQuantity(raw: string): string | null {
  const value = raw.trim().replace(",", ".");
  if (!/^\d{1,10}(\.\d{1,4})?$/.test(value)) return null;
  return Number(value) > 0 ? value : null;
}
