"use client";

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";

import { enqueue, onSynced, useOutboxStore, type OutboxEntry } from "@/lib/offline/outbox";
import { useRealtime } from "@/lib/realtime/use-realtime";
import { uuid7 } from "@/lib/ids";
import { useCan, useSurface } from "@/lib/surface";

import { api, unwrap, type Schemas } from "./client";
import {
  entryCheckId,
  overlayCheck,
  overlayOpenChecks,
  posUrls,
  type Check,
  type CheckSummary,
  type OverlayContext,
} from "./pos-offline";

export type { Check, CheckSummary, OrderItem, Catalog } from "./pos-offline";
export type FloorTable = Schemas["TableState"];
export type Floor = Schemas["Floor"];
export type ReasonCode = Schemas["ReasonCode"];
export type Discount = Schemas["Discount"];

export const posKeys = {
  all: (loc: string) => ["pos", loc] as const,
  catalog: (loc: string) => ["pos", loc, "catalog"] as const,
  floor: (loc: string) => ["pos", loc, "floor"] as const,
  openChecks: (loc: string) => ["pos", loc, "checks", "open"] as const,
  closedChecks: (loc: string) => ["pos", loc, "checks", "closed"] as const,
  check: (loc: string, id: string) => ["pos", loc, "check", id] as const,
  settings: (loc: string) => ["pos", loc, "settings"] as const,
  reasons: (loc: string) => ["pos", loc, "reasons"] as const,
  discounts: (loc: string) => ["pos", loc, "discounts"] as const,
  servers: (loc: string) => ["pos", loc, "servers"] as const,
};

// --- Device cache: what the POS needs to keep taking orders offline (POS-09) ---------------------

const CACHE_PREFIX = "orion.pos.cache.v1";

function readCache<T>(key: readonly string[]): T | undefined {
  try {
    const raw = globalThis.localStorage?.getItem(`${CACHE_PREFIX}:${key.join(":")}`);
    return raw ? (JSON.parse(raw) as T) : undefined;
  } catch {
    return undefined;
  }
}

function writeCache(key: readonly string[], value: unknown) {
  try {
    globalThis.localStorage?.setItem(`${CACHE_PREFIX}:${key.join(":")}`, JSON.stringify(value));
  } catch {
    // Storage full or blocked: the in-memory query cache still works for this tab.
  }
}

/** A query whose last good answer is kept on the device and shown first (refetched right away). */
function useCachedQuery<T>(key: readonly string[], fetcher: () => Promise<T>, options: { enabled?: boolean } = {}) {
  const query = useQuery({
    queryKey: key,
    queryFn: fetcher,
    initialData: () => readCache<T>(key),
    initialDataUpdatedAt: 0,
    staleTime: 30_000,
    gcTime: Infinity,
    enabled: options.enabled ?? true,
  });
  const { data, dataUpdatedAt } = query;
  useEffect(() => {
    if (data !== undefined && dataUpdatedAt > 0) writeCache(key, data);
    // key is a stable tuple of strings; join keeps the effect from firing on identity changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, dataUpdatedAt, key.join(":")]);
  return query;
}

const path = (loc: string) => ({ params: { path: { location_id: loc } } });

export function useCatalog(loc: string) {
  return useCachedQuery(posKeys.catalog(loc), async () =>
    unwrap(await api.GET("/api/v1/locations/{location_id}/menu/catalog", path(loc))),
  );
}

export function useFloor(loc: string) {
  return useCachedQuery(posKeys.floor(loc), async () =>
    unwrap(await api.GET("/api/v1/locations/{location_id}/floor", path(loc))),
  );
}

export function useOrderSettings(loc: string) {
  return useCachedQuery(posKeys.settings(loc), async () =>
    unwrap(await api.GET("/api/v1/locations/{location_id}/orders/settings", path(loc))),
  );
}

export function useReasonCodes(loc: string) {
  return useCachedQuery(posKeys.reasons(loc), async () =>
    unwrap(await api.GET("/api/v1/locations/{location_id}/reason-codes", path(loc))),
  );
}

export function useDiscounts(loc: string) {
  return useCachedQuery(posKeys.discounts(loc), async () =>
    unwrap(await api.GET("/api/v1/locations/{location_id}/discounts", path(loc))),
  );
}

function useServerOpenChecks(loc: string) {
  return useCachedQuery(posKeys.openChecks(loc), async () =>
    unwrap(
      await api.GET("/api/v1/locations/{location_id}/checks", {
        params: { path: { location_id: loc }, query: { status: "open" } },
      }),
    ),
  );
}

export function useClosedChecks(loc: string, enabled = true) {
  return useQuery({
    queryKey: posKeys.closedChecks(loc),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/checks", {
          params: { path: { location_id: loc }, query: { status: "closed" } },
        }),
      ),
    enabled,
  });
}

/** People a check can be handed to: the team list for managers, else servers seen on checks. */
export function useServers(loc: string, openChecks: CheckSummary[]) {
  const canSeeTeam = useCan("staff.view");
  const { user } = useSurface();
  const staffId = useMyStaffId(loc);
  const team = useQuery({
    queryKey: posKeys.servers(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/staff/employees", path(loc))),
    enabled: canSeeTeam,
    staleTime: 5 * 60_000,
  });
  return useMemo(() => {
    const byId = new Map<number, string>();
    for (const e of team.data ?? []) {
      if (e.roles.some((r) => ["server", "cashier", "shift_manager", "gm", "owner"].includes(r)))
        byId.set(e.user_id, e.name);
    }
    for (const c of openChecks) byId.set(c.server_id, c.server_name);
    if (user && staffId !== null) byId.set(staffId, user.name);
    return [...byId.entries()].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
  }, [team.data, openChecks, user, staffId]);
}

/** The signed-in person's staff id at this location (checks name servers by this id). */
export function useMyStaffId(loc: string): number | null {
  const { user } = useSurface();
  const me = useCachedQuery(
    ["pos", loc, "me", user?.id ?? ""],
    async () => unwrap(await api.GET("/api/v1/locations/{location_id}/staff/me", path(loc))),
    { enabled: Boolean(user) },
  );
  return me.data?.user_id ?? null;
}

// --- Overlay: server state + pending outbox writes -----------------------------------------------

export function useOverlayContext(loc: string): OverlayContext {
  const { location, user } = useSurface();
  const catalog = useCatalog(loc).data;
  const settings = useOrderSettings(loc).data;
  const staffId = useMyStaffId(loc);
  return useMemo(
    () => ({
      currency: location.currency,
      catalog,
      settings,
      user: user ? { id: String(staffId ?? 0), name: user.name } : null,
      pricesIncludeTax: location.prices_include_tax,
    }),
    [location.currency, location.prices_include_tax, catalog, settings, user, staffId],
  );
}

function usePosEntries(): OutboxEntry[] {
  return useOutboxStore((s) => s.entries);
}

/** True while the outbox still holds the write that opens this check (it isn't on the server yet). */
function opensOffline(entries: OutboxEntry[], checkId: string) {
  return entries.some((e) => e.method === "POST" && e.url.endsWith("/checks") && entryCheckId(e) === checkId);
}

export function usePosCheck(loc: string, checkId: string | null) {
  const entries = usePosEntries();
  const ctx = useOverlayContext(loc);
  const unsynced = checkId ? opensOffline(entries, checkId) : false;
  const query = useQuery({
    queryKey: posKeys.check(loc, checkId ?? ""),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/checks/{check_id}", {
          params: { path: { location_id: loc, check_id: checkId ?? "" } },
        }),
      ),
    enabled: Boolean(checkId) && !unsynced,
    gcTime: Infinity,
  });
  const overlaid = useMemo(
    () => (checkId ? overlayCheck(checkId, query.data, entries, ctx) : null),
    [checkId, query.data, entries, ctx],
  );
  return { ...query, overlaid, check: overlaid?.check };
}

export function useOpenChecks(loc: string) {
  const entries = usePosEntries();
  const ctx = useOverlayContext(loc);
  const queryClient = useQueryClient();
  const query = useServerOpenChecks(loc);
  const checks = useMemo(
    () =>
      overlayOpenChecks(query.data ?? [], entries, ctx, (id) =>
        queryClient.getQueryData<Check>(posKeys.check(loc, id)),
      ),
    [query.data, entries, ctx, queryClient, loc],
  );
  return { ...query, checks };
}

// --- Queued writes (outbox): work offline, replay safely ------------------------------------------

export interface NewLine {
  item_id: string;
  quantity: number;
  seat: number;
  course?: string;
  modifiers?: { option_id: string; children?: { option_id: string }[] }[];
  notes?: string;
  allergy?: string;
}

export interface PosLabels {
  open: (table: string) => string;
  add: (table: string) => string;
  change: (table: string) => string;
  remove: (table: string) => string;
  send: (table: string) => string;
  course: (table: string) => string;
  pay: (table: string) => string;
  close: (table: string) => string;
  print: (table: string) => string;
  discard: (table: string) => string;
}

/** POS writes that must keep working offline. Each returns the client id it used. */
export function posQueue(loc: string, labels: PosLabels) {
  return {
    openCheck(body: { mode: "table" | "counter"; seating_id?: string | null; table_label?: string; covers: number }) {
      const id = uuid7();
      enqueue({
        method: "POST",
        url: posUrls.checks(loc),
        body: { id, ...body },
        label: labels.open(body.table_label ?? ""),
        group: id,
      });
      return id;
    },
    updateCheck(checkId: string, table: string, body: { covers?: number; notes?: string }) {
      enqueue({ method: "PATCH", url: posUrls.check(loc, checkId), body, label: labels.change(table), group: checkId });
    },
    addItems(checkId: string, table: string, lines: NewLine[], send = false) {
      const withIds = lines.map((l) => ({ id: uuid7(), ...l }));
      enqueue({
        method: "POST",
        url: posUrls.items(loc, checkId),
        body: { items: withIds, send },
        label: labels.add(table),
        group: checkId,
      });
      return withIds.map((l) => l.id);
    },
    updateItem(
      checkId: string,
      table: string,
      itemId: string,
      body: Partial<{ quantity: number; seat: number; course: string; notes: string; allergy: string }>,
    ) {
      enqueue({
        method: "PATCH",
        url: posUrls.item(loc, checkId, itemId),
        body,
        label: labels.change(table),
        group: checkId,
      });
    },
    /** Remove an unsent item (no approval, not audited). Sent items use ``useVoidItem``. */
    removeItem(checkId: string, table: string, itemId: string) {
      enqueue({
        method: "POST",
        url: posUrls.voidItem(loc, checkId, itemId),
        body: { reason: "" },
        label: labels.remove(table),
        group: checkId,
      });
    },
    send(checkId: string, table: string, itemIds?: string[]) {
      enqueue({
        method: "POST",
        url: posUrls.send(loc, checkId),
        body: itemIds ? { item_ids: itemIds } : {},
        label: labels.send(table),
        group: checkId,
      });
    },
    course(checkId: string, table: string, course: string, action: "hold" | "fire", fireAt?: string | null) {
      enqueue({
        method: "POST",
        url: posUrls.courses(loc, checkId),
        body: action === "hold" ? { course, action, fire_at: fireAt ?? null } : { course, action },
        label: labels.course(table),
        group: checkId,
      });
    },
    payCash(
      checkId: string,
      table: string,
      body: { amount: number; tip: number; tendered: number; seat?: number | null; drawer_id?: string | null },
      currency: string,
    ) {
      const id = uuid7();
      enqueue({
        method: "POST",
        url: posUrls.payments(loc, checkId),
        body: {
          id,
          tender: "cash",
          amount: { amount: body.amount, currency },
          tip: { amount: body.tip, currency },
          tendered: { amount: body.tendered, currency },
          seat: body.seat ?? null,
          ...(body.drawer_id ? { drawer_id: body.drawer_id } : {}),
        },
        label: labels.pay(table),
        group: checkId,
      });
      return id;
    },
    close(checkId: string, table: string) {
      enqueue({
        method: "POST",
        url: posUrls.actions(loc, checkId),
        body: { action: "close", reason: "" },
        label: labels.close(table),
        group: checkId,
      });
    },
    /** Drop a counter order nobody rang anything on (no approval: nothing was sent). */
    discardEmpty(checkId: string, table: string) {
      enqueue({
        method: "POST",
        url: posUrls.actions(loc, checkId),
        body: { action: "void", reason: "" },
        label: labels.discard(table),
        group: checkId,
      });
    },
    print(checkId: string, table: string) {
      enqueue({
        method: "POST",
        url: posUrls.actions(loc, checkId),
        body: { action: "print", reason: "" },
        label: labels.print(table),
        group: checkId,
      });
    },
  };
}

// --- Online-only actions (need a manager or the server's answer right away) ----------------------

function setCheck(queryClient: QueryClient, loc: string, check: Check) {
  queryClient.setQueryData(posKeys.check(loc, check.id), check);
  void queryClient.invalidateQueries({ queryKey: posKeys.openChecks(loc) });
}

const checkPath = (loc: string, checkId: string) => ({ location_id: loc, check_id: checkId });

export function useCheckMutations(loc: string, checkId: string) {
  const queryClient = useQueryClient();
  const done = (check: Check) => setCheck(queryClient, loc, check);
  return {
    voidItem: useMutation({
      mutationFn: async (v: { itemId: string; reason: string; wasMade: boolean | null; token?: string }) =>
        unwrap(
          await api.POST("/api/v1/locations/{location_id}/checks/{check_id}/items/{item_id}/void", {
            params: { path: { ...checkPath(loc, checkId), item_id: v.itemId } },
            body: { reason: v.reason, was_made: v.wasMade, approval_token: v.token },
          }),
        ),
      onSuccess: done,
    }),
    discount: useMutation({
      mutationFn: async (v: {
        discountId?: string;
        kind?: "percent" | "amount";
        value?: number;
        name?: string;
        itemId?: string;
        comp: boolean;
        reason: string;
        token?: string;
      }) =>
        unwrap(
          await api.POST("/api/v1/locations/{location_id}/checks/{check_id}/discounts", {
            params: { path: checkPath(loc, checkId) },
            body: {
              discount_id: v.discountId,
              kind: v.kind,
              value: v.value,
              name: v.name ?? "",
              item_id: v.itemId,
              comp: v.comp,
              reason: v.reason,
              approval_token: v.token,
            },
          }),
        ),
      onSuccess: done,
    }),
    removeDiscount: useMutation({
      mutationFn: async (appliedId: string) => {
        unwrap(
          await api.DELETE("/api/v1/locations/{location_id}/checks/{check_id}/discounts/{applied_id}", {
            params: { path: { ...checkPath(loc, checkId), applied_id: appliedId } },
          }),
        );
        return unwrap(
          await api.GET("/api/v1/locations/{location_id}/checks/{check_id}", {
            params: { path: checkPath(loc, checkId) },
          }),
        );
      },
      onSuccess: done,
    }),
    transfer: useMutation({
      mutationFn: async (v: { targetCheckId: string; itemIds: string[] }) =>
        unwrap(
          await api.POST("/api/v1/locations/{location_id}/checks/{check_id}/transfer", {
            params: { path: checkPath(loc, checkId) },
            body: { target_check_id: v.targetCheckId, item_ids: v.itemIds },
          }),
        ),
      onSuccess: (check, v) => {
        done(check);
        void queryClient.invalidateQueries({ queryKey: posKeys.check(loc, v.targetCheckId) });
      },
    }),
    merge: useMutation({
      mutationFn: async (otherCheckId: string) =>
        unwrap(
          await api.POST("/api/v1/locations/{location_id}/checks/{check_id}/merge", {
            params: { path: checkPath(loc, checkId) },
            body: { other_check_id: otherCheckId },
          }),
        ),
      onSuccess: (check) => {
        done(check);
        void queryClient.invalidateQueries({ queryKey: posKeys.floor(loc) });
      },
    }),
    setServer: useMutation({
      mutationFn: async (serverId: number) =>
        unwrap(
          await api.POST("/api/v1/locations/{location_id}/checks/{check_id}/server", {
            params: { path: checkPath(loc, checkId) },
            body: { server_id: serverId },
          }),
        ),
      onSuccess: done,
    }),
    /** GST-03: attach (or remove) the guest on an open check so points and rewards apply. Needs a connection. */
    setGuest: useMutation({
      mutationFn: async (guestId: string | null) =>
        unwrap(
          await api.PATCH("/api/v1/locations/{location_id}/checks/{check_id}", {
            params: { path: checkPath(loc, checkId) },
            body: { guest_id: guestId },
          }),
        ),
      onSuccess: done,
    }),
    action: useMutation({
      mutationFn: async (v: { action: "reopen" | "void" | "print" | "close"; reason?: string; token?: string }) =>
        unwrap(
          await api.POST("/api/v1/locations/{location_id}/checks/{check_id}/actions", {
            params: { path: checkPath(loc, checkId) },
            body: { action: v.action, reason: v.reason ?? "", approval_token: v.token },
          }),
        ),
      onSuccess: (check) => {
        done(check);
        void queryClient.invalidateQueries({ queryKey: posKeys.closedChecks(loc) });
        void queryClient.invalidateQueries({ queryKey: posKeys.floor(loc) });
      },
    }),
  };
}

/** Seat a party at a table from the POS (needs a connection: the server picks the seating id). */
export function useSeatTable(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (v: { tableId: string; covers: number; serverId?: number }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/floor/seatings", {
          params: path(loc).params,
          body: { table_ids: [v.tableId], covers: v.covers, server_id: v.serverId ?? null },
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: posKeys.floor(loc) }),
  });
}

export function useCleanTable(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (tableId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/floor/tables/{table_id}/clean", {
          params: { path: { location_id: loc, table_id: tableId } },
        }),
      ),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: posKeys.floor(loc) }),
  });
}

// --- Keeping screens current: sync results and realtime hints -----------------------------------

function looksLikeCheck(value: unknown): value is Check {
  return typeof value === "object" && value !== null && "items" in value && "version" in value;
}

/**
 * Mount once per POS screen: applies outbox results to the cache, and listens on the ``pos`` and
 * ``host`` topics (check.updated, payment.result, item.ready, menu.86_changed, floor changes).
 */
export function usePosLiveUpdates(loc: string, onItemReady?: (checkId: string) => void) {
  const queryClient = useQueryClient();

  useEffect(
    () =>
      onSynced((entry, result) => {
        const checkId = entryCheckId(entry);
        if (looksLikeCheck(result)) {
          queryClient.setQueryData(posKeys.check(loc, result.id), result);
        } else if (checkId) {
          void queryClient.invalidateQueries({ queryKey: posKeys.check(loc, checkId) });
        }
        if (checkId) void queryClient.invalidateQueries({ queryKey: ["pos", loc, "payments", checkId] });
        void queryClient.invalidateQueries({ queryKey: posKeys.openChecks(loc) });
        void queryClient.invalidateQueries({ queryKey: posKeys.floor(loc) });
      }),
    [queryClient, loc],
  );

  const refetchAll = () => void queryClient.invalidateQueries({ queryKey: posKeys.all(loc) });

  useRealtime(
    loc,
    "pos",
    (event) => {
      const checkId = typeof event.data.check_id === "string" ? event.data.check_id : null;
      if (event.event === "check.updated" && checkId) {
        const cached = queryClient.getQueryData<Check>(posKeys.check(loc, checkId));
        const version = Number(event.data.version ?? 0);
        if (cached && cached.version < version)
          void queryClient.invalidateQueries({ queryKey: posKeys.check(loc, checkId) });
        void queryClient.invalidateQueries({ queryKey: posKeys.openChecks(loc) });
      } else if (event.event === "payment.result" && checkId) {
        void queryClient.invalidateQueries({ queryKey: ["pos", loc, "payments", checkId] });
        void queryClient.invalidateQueries({ queryKey: posKeys.check(loc, checkId) });
      } else if (event.event === "item.ready" && checkId) {
        void queryClient.invalidateQueries({ queryKey: posKeys.check(loc, checkId) });
        onItemReady?.(checkId);
      } else if (event.event === "menu.86_changed") {
        const itemId = String(event.data.item_id ?? "");
        const is86d = Boolean(event.data.is_86d);
        queryClient.setQueryData<Schemas["Catalog"]>(posKeys.catalog(loc), (catalog) =>
          catalog
            ? { ...catalog, items: catalog.items.map((i) => (i.id === itemId ? { ...i, is_86d: is86d } : i)) }
            : catalog,
        );
        void queryClient.invalidateQueries({ queryKey: posKeys.catalog(loc) });
      }
    },
    refetchAll,
  );

  useRealtime(loc, "host", () => void queryClient.invalidateQueries({ queryKey: posKeys.floor(loc) }), refetchAll);
}
