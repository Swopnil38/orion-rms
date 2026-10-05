"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";
import { saveBlob } from "./reports";

export type FoodCost = Schemas["FoodCost"];
export type FoodCostLine = Schemas["FoodCostLine"];
export type PnL = Schemas["PnL"];
export type Expense = Schemas["Expense"];
export type ExpenseWrite = Schemas["ExpenseWriteRequest"];
export type ExpenseCategory = Schemas["ExpenseCategoryEnum"];
export type OrgPnL = Schemas["OrgPnL"];
export type LocationOverview = Schemas["LocationOverview"];

export const EXPENSE_CATEGORIES: readonly ExpenseCategory[] = [
  "rent",
  "utilities",
  "marketing",
  "repairs",
  "supplies",
  "other",
];

/** An inclusive range of business days ("YYYY-MM-DD"). */
export interface Period {
  start: string;
  end: string;
}

export const financeKeys = {
  all: (loc: string) => ["locations", loc, "finance"] as const,
  foodCost: (loc: string, p: Period) => ["locations", loc, "finance", "food-cost", p.start, p.end] as const,
  pnl: (loc: string, p: Period) => ["locations", loc, "finance", "pnl", p.start, p.end] as const,
  expenses: (loc: string, p: Period) => ["locations", loc, "finance", "expenses", p.start, p.end] as const,
  expensesAll: (loc: string) => ["locations", loc, "finance", "expenses"] as const,
  orgOverview: (org: string | null) => ["org", "overview", org] as const,
  orgPnl: (org: string | null, p: Period, locations: string) => ["org", "pnl", org, p.start, p.end, locations] as const,
};

const path = (loc: string) => ({ path: { location_id: loc } });

// --- FIN-04 food cost ---------------------------------------------------------------------------

export function useFoodCost(loc: string, period: Period) {
  return useQuery({
    queryKey: financeKeys.foodCost(loc, period),
    queryFn: async (): Promise<FoodCost> => {
      const data = unwrap(
        await api.GET("/api/v1/locations/{location_id}/reports/food-cost", {
          params: { ...path(loc), query: period },
        }),
      );
      // The same endpoint serves CSV with ?export=csv; without it the body is always JSON.
      if (typeof data === "string") throw new Error("Unexpected CSV response");
      return data;
    },
  });
}

/** Downloads one of the finance exports through the typed client (FIN-04, FIN-05). */
export function useFinanceDownload(loc: string) {
  return useMutation({
    mutationFn: async ({ kind, period }: { kind: "food-cost" | "pnl"; period: Period }) => {
      const query = { ...period, export: "csv" as const };
      const blob =
        kind === "food-cost"
          ? unwrap(
              await api.GET("/api/v1/locations/{location_id}/reports/food-cost", {
                params: { ...path(loc), query },
                parseAs: "blob",
              }),
            )
          : unwrap(
              await api.GET("/api/v1/locations/{location_id}/reports/pnl", {
                params: { ...path(loc), query },
                parseAs: "blob",
              }),
            );
      const filename = `${kind}-${period.start}-${period.end}.csv`;
      saveBlob(blob as Blob, filename);
      return filename;
    },
  });
}

// --- FIN-05 P&L lite ----------------------------------------------------------------------------

export function usePnl(loc: string, period: Period) {
  return useQuery({
    queryKey: financeKeys.pnl(loc, period),
    queryFn: async (): Promise<PnL> => {
      const data = unwrap(
        await api.GET("/api/v1/locations/{location_id}/reports/pnl", {
          params: { ...path(loc), query: period },
        }),
      );
      if (typeof data === "string") throw new Error("Unexpected CSV response");
      return data;
    },
  });
}

export function useExpenses(loc: string, period: Period) {
  return useQuery({
    queryKey: financeKeys.expenses(loc, period),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/expenses", { params: { ...path(loc), query: period } })),
  });
}

/** Creates (no ``id``) or edits an expense. Both change the P&L, so its queries refresh too. */
export function useSaveExpense(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: ExpenseWrite }) =>
      id
        ? unwrap(
            await api.PATCH("/api/v1/locations/{location_id}/expenses/{expense_id}", {
              params: { path: { location_id: loc, expense_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/expenses", { params: path(loc), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: financeKeys.all(loc) }),
  });
}

/** Voids an expense: it leaves the P&L but the row is kept on the server for the audit trail. */
export function useVoidExpense(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (expenseId: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/expenses/{expense_id}", {
          params: { path: { location_id: loc, expense_id: expenseId } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: financeKeys.all(loc) }),
  });
}

// --- Multi-location (R2) ------------------------------------------------------------------------

export function useOrgOverview(organization: string | null, enabled = true) {
  return useQuery({
    queryKey: financeKeys.orgOverview(organization),
    enabled,
    refetchInterval: 60_000,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/org/overview", {
          params: { query: organization ? { organization } : {} },
        }),
      ),
  });
}

export function useOrgPnl(organization: string | null, period: Period, locations: readonly string[], enabled = true) {
  const csv = [...locations].sort().join(",");
  return useQuery({
    queryKey: financeKeys.orgPnl(organization, period, csv),
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/org/pnl", {
          params: {
            query: { ...period, ...(organization ? { organization } : {}), ...(csv ? { locations: csv } : {}) },
          },
        }),
      ),
  });
}
