"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useSyncExternalStore } from "react";

import { uuid7 } from "@/lib/ids";

import { api, unwrap, type Schemas } from "./client";
import { posKeys } from "./orders";

export type Payment = Schemas["Payment"];
export type CheckPayments = Schemas["CheckPayments"];
export type SplitPart = Schemas["SplitPart"];
export type DrawerSession = Schemas["DrawerSession"];
export type Receipt = Schemas["CheckReceipt"];
export type ShiftReport = Schemas["ShiftReport"];

export const payKeys = {
  payments: (loc: string, checkId: string) => ["pos", loc, "payments", checkId] as const,
  split: (loc: string, checkId: string, by: string, ways: number, items: string) =>
    ["pos", loc, "payments", checkId, "split", by, ways, items] as const,
  receipt: (loc: string, checkId: string) => ["pos", loc, "receipt", checkId] as const,
  drawers: (loc: string) => ["pos", loc, "drawers"] as const,
  sessions: (loc: string) => ["pos", loc, "drawer-sessions"] as const,
  shift: (loc: string) => ["pos", loc, "shift"] as const,
};

const checkPath = (loc: string, checkId: string) => ({ params: { path: { location_id: loc, check_id: checkId } } });

export function useCheckPayments(loc: string, checkId: string, enabled = true) {
  return useQuery({
    queryKey: payKeys.payments(loc, checkId),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/checks/{check_id}/payments", checkPath(loc, checkId))),
    enabled,
    // A card payment waits on the reader; the webhook result also arrives as a realtime hint.
    refetchInterval: (query) => (query.state.data?.payments.some((p) => p.status === "pending") ? 2000 : false),
  });
}

export function useSplit(
  loc: string,
  checkId: string,
  by: "even" | "seat" | "items" | null,
  ways: number,
  itemIds: string[],
) {
  const items = itemIds.join(",");
  return useQuery({
    queryKey: payKeys.split(loc, checkId, by ?? "", ways, items),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/checks/{check_id}/split", {
          params: {
            path: { location_id: loc, check_id: checkId },
            query: { by: by ?? "even", ways, item_ids: items || undefined },
          },
        }),
      ),
    enabled: by !== null && (by !== "items" || itemIds.length > 0),
  });
}

function useInvalidateCheck(loc: string, checkId: string) {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: payKeys.payments(loc, checkId) });
    void queryClient.invalidateQueries({ queryKey: posKeys.check(loc, checkId) });
    void queryClient.invalidateQueries({ queryKey: posKeys.openChecks(loc) });
  };
}

/** Card on a Stripe Terminal reader (server-driven). Needs a connection (POS-09: no offline cards). */
export function useCardPayment(loc: string, checkId: string, currency: string) {
  const invalidate = useInvalidateCheck(loc, checkId);
  return useMutation({
    mutationFn: async (v: { amount: number; tip: number; readerId: string; seat?: number | null }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/checks/{check_id}/payments", {
          ...checkPath(loc, checkId),
          // The payment id doubles as the Stripe idempotency key, so a retry never charges twice.
          body: {
            id: uuid7(),
            tender: "card",
            amount: { amount: v.amount, currency },
            tip: { amount: v.tip, currency },
            reader_id: v.readerId,
            seat: v.seat ?? null,
          },
        }),
      ),
    onSettled: invalidate,
  });
}

export function useCancelPayment(loc: string, checkId: string) {
  const invalidate = useInvalidateCheck(loc, checkId);
  return useMutation({
    mutationFn: async (paymentId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/payments/{payment_id}/cancel", {
          params: { path: { location_id: loc, payment_id: paymentId } },
        }),
      ),
    onSettled: invalidate,
  });
}

export function useRefund(loc: string, checkId: string, currency: string) {
  const invalidate = useInvalidateCheck(loc, checkId);
  return useMutation({
    mutationFn: async (v: {
      paymentId: string;
      amount: number;
      tip: number;
      reason: string;
      token?: string;
      drawerId?: string | null;
    }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/payments/{payment_id}/refunds", {
          params: { path: { location_id: loc, payment_id: v.paymentId } },
          body: {
            amount: { amount: v.amount, currency },
            tip_amount: { amount: v.tip, currency },
            reason: v.reason,
            approval_token: v.token,
            drawer_id: v.drawerId ?? null,
          },
        }),
      ),
    onSettled: invalidate,
  });
}

export function useReceipt(loc: string, checkId: string, enabled = true) {
  return useQuery({
    queryKey: payKeys.receipt(loc, checkId),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/checks/{check_id}/receipt", checkPath(loc, checkId))),
    enabled,
  });
}

export function useEmailReceipt(loc: string, checkId: string) {
  return useMutation({
    mutationFn: async (email: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/checks/{check_id}/receipt/email", {
          ...checkPath(loc, checkId),
          body: email ? { email } : {},
        }),
      ),
  });
}

// --- Cash drawers (POS-08) -----------------------------------------------------------------------

const locPath = (loc: string) => ({ params: { path: { location_id: loc } } });

export function useDrawers(loc: string, enabled: boolean) {
  return useQuery({
    queryKey: payKeys.drawers(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/drawers", locPath(loc))),
    enabled,
  });
}

export function useDrawerSessions(loc: string, enabled: boolean) {
  return useQuery({
    queryKey: payKeys.sessions(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/drawer-sessions", locPath(loc))),
    enabled,
  });
}

function useInvalidateDrawers(loc: string) {
  const queryClient = useQueryClient();
  return () => void queryClient.invalidateQueries({ queryKey: payKeys.sessions(loc) });
}

export function useOpenDrawer(loc: string, currency: string) {
  const invalidate = useInvalidateDrawers(loc);
  return useMutation({
    mutationFn: async (v: { drawerId: string; float: number }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/drawers/{drawer_id}/open", {
          params: { path: { location_id: loc, drawer_id: v.drawerId } },
          body: { opening_float: { amount: v.float, currency } },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useDrawerMovement(loc: string, currency: string) {
  const invalidate = useInvalidateDrawers(loc);
  return useMutation({
    mutationFn: async (v: { sessionId: string; kind: "pay_in" | "pay_out"; amount: number; reason: string }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/drawer-sessions/{session_id}/movements", {
          params: { path: { location_id: loc, session_id: v.sessionId } },
          body: { kind: v.kind, amount: { amount: v.amount, currency }, reason: v.reason },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useCloseDrawer(loc: string, currency: string) {
  const invalidate = useInvalidateDrawers(loc);
  return useMutation({
    mutationFn: async (v: { sessionId: string; counted: number }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/drawer-sessions/{session_id}/close", {
          params: { path: { location_id: loc, session_id: v.sessionId } },
          body: { counted_cash: { amount: v.counted, currency } },
        }),
      ),
    onSuccess: invalidate,
  });
}

export function useShiftReport(loc: string) {
  return useQuery({
    queryKey: payKeys.shift(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/reports/shift", locPath(loc))),
  });
}

// --- Per-device POS settings: which card reader and cash drawer this tablet uses -----------------

const SETTING_PREFIX = "orion.pos.device";
const listeners = new Set<() => void>();

function settingKey(loc: string, name: "reader" | "drawer") {
  return `${SETTING_PREFIX}:${loc}:${name}`;
}

function readSetting(key: string): string {
  try {
    return globalThis.localStorage?.getItem(key) ?? "";
  } catch {
    return "";
  }
}

/** A value remembered on this tablet (e.g. card reader id), shared by every screen. */
export function useDeviceSetting(loc: string, name: "reader" | "drawer"): [string, (value: string) => void] {
  const key = settingKey(loc, name);
  const value = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => readSetting(key),
    () => "",
  );
  const set = useCallback(
    (next: string) => {
      try {
        globalThis.localStorage?.setItem(key, next);
      } catch {
        // Not persisted; nothing else to do.
      }
      for (const l of listeners) l();
    },
    [key],
  );
  return [value, set];
}
