"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { uuid7 } from "@/lib/ids";

import { api, unwrap, type Schemas } from "./client";
import { posKeys } from "./orders";
import { payKeys } from "./payments";

export type HouseAccount = Schemas["HouseAccount"];
export type HouseAccountWrite = Schemas["HouseAccountWriteRequest"];
export type HouseStatement = Schemas["HouseStatement"];
export type HouseEntry = Schemas["HouseEntry"];
export type SettlementMethod = Schemas["MethodEnum"];
export const SETTLEMENT_METHODS: readonly SettlementMethod[] = ["cash", "check", "card", "bank_transfer", "other"];

export const houseKeys = {
  all: (loc: string) => ["locations", loc, "house-accounts"] as const,
  list: (loc: string) => ["locations", loc, "house-accounts", "list"] as const,
  statement: (loc: string, id: string, start: string, end: string) =>
    ["locations", loc, "house-accounts", "statement", id, start, end] as const,
};

/**
 * Accounts of the organization. People who can only take payments get names (no balances);
 * managers (``payments.house_accounts``) get balances, limits and closed accounts too (POS-04).
 */
export function useHouseAccounts(loc: string, enabled = true) {
  return useQuery({
    queryKey: houseKeys.list(loc),
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/house-accounts", { params: { path: { location_id: loc } } }),
      ),
  });
}

export function useSaveHouseAccount(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: HouseAccountWrite }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/house-accounts/{account_id}", {
              params: { path: { location_id: loc, account_id: id } },
              body,
            }),
          )
        : unwrap(
            await api.POST("/api/v1/locations/{location_id}/house-accounts", {
              params: { path: { location_id: loc } },
              body,
            }),
          ),
    onSuccess: () => qc.invalidateQueries({ queryKey: houseKeys.all(loc) }),
  });
}

export function useHouseStatement(loc: string, accountId: string | null, start: string, end: string) {
  return useQuery({
    queryKey: houseKeys.statement(loc, accountId ?? "", start, end),
    enabled: accountId !== null,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/house-accounts/{account_id}/statement", {
          params: { path: { location_id: loc, account_id: accountId ?? "" }, query: { start, end } },
        }),
      ),
  });
}

/**
 * The customer pays (part of) what they owe. The form keeps one id for its lifetime so a retry
 * after a lost response records the payment once.
 */
export function useRecordHousePayment(loc: string, currency: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: {
      accountId: string;
      amount: number;
      method: SettlementMethod;
      reference: string;
      clientId: string;
    }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/house-accounts/{account_id}/payments", {
          params: { path: { location_id: loc, account_id: v.accountId } },
          body: { id: v.clientId, amount: { amount: v.amount, currency }, method: v.method, reference: v.reference },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: houseKeys.all(loc) }),
  });
}

/** Charge (part of) a check to a house account at the POS pay screen (POS-04). Needs a connection. */
export function useHouseCharge(loc: string, checkId: string, currency: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: {
      accountId: string;
      amount: number;
      tip: number;
      seat?: number | null;
      token?: string;
      /** Stable for one attempt (reused by the approval retry) so a replay returns the same payment. */
      clientId: string;
    }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/checks/{check_id}/payments", {
          params: { path: { location_id: loc, check_id: checkId } },
          body: {
            id: v.clientId,
            tender: "house",
            amount: { amount: v.amount, currency },
            tip: { amount: v.tip, currency },
            seat: v.seat ?? null,
            house_account_id: v.accountId,
            approval_token: v.token,
          },
        }),
      ),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: payKeys.payments(loc, checkId) });
      void qc.invalidateQueries({ queryKey: posKeys.check(loc, checkId) });
      void qc.invalidateQueries({ queryKey: posKeys.openChecks(loc) });
      void qc.invalidateQueries({ queryKey: houseKeys.all(loc) });
    },
  });
}

/** A fresh id for one form or attempt. */
export const newClientId = (): string => uuid7();
