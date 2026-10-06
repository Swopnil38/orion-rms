"use client";

import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";
import { saveBlob } from "./reports";

export type LedgerAccount = Schemas["LedgerAccount"];
export type LedgerAccountType = Schemas["TypeEnum"];
export type LedgerEntry = Schemas["LedgerEntry"];
export type LedgerEntryDetail = Schemas["LedgerEntryDetail"];
export type LedgerEntrySource = Schemas["SourceEnum"];
export type LedgerManualEntry = Schemas["LedgerManualEntryWriteRequest"];
export type LedgerProfitLoss = Schemas["LedgerProfitLoss"];
export type LedgerBalanceSheet = Schemas["LedgerBalanceSheet"];
export type LedgerTrialBalance = Schemas["LedgerTrialBalance"];
export type LedgerGeneralLedger = Schemas["LedgerGeneralLedger"];

export const LEDGER_ACCOUNT_TYPES: readonly LedgerAccountType[] = [
  "asset",
  "liability",
  "equity",
  "revenue",
  "expense",
];
export const LEDGER_SOURCES: readonly LedgerEntrySource[] = ["daily_sales", "expense", "manual", "reversal"];

export interface EntryFilters {
  start?: string;
  end?: string;
  source?: LedgerEntrySource;
  page?: number;
  pageSize?: number;
}

export interface Range {
  start: string;
  end: string;
}

export const ledgerKeys = {
  all: (loc: string) => ["locations", loc, "ledger"] as const,
  accounts: (loc: string, inactive: boolean) => ["locations", loc, "ledger", "accounts", inactive] as const,
  entries: (loc: string, f: EntryFilters) => ["locations", loc, "ledger", "entries", f] as const,
  entry: (loc: string, id: string) => ["locations", loc, "ledger", "entry", id] as const,
  period: (loc: string) => ["locations", loc, "ledger", "period"] as const,
  pnl: (loc: string, r: Range) => ["locations", loc, "ledger", "pnl", r.start, r.end] as const,
  balanceSheet: (loc: string, asOf: string) => ["locations", loc, "ledger", "balance-sheet", asOf] as const,
  trialBalance: (loc: string, asOf: string) => ["locations", loc, "ledger", "trial-balance", asOf] as const,
  generalLedger: (loc: string, account: string, r: Range, page: number) =>
    ["locations", loc, "ledger", "general-ledger", account, r.start, r.end, page] as const,
};

const path = (loc: string) => ({ path: { location_id: loc } });

/** The reports share one endpoint with CSV; without ``export`` the body is always JSON. */
function json<T>(data: T | string): T {
  if (typeof data === "string") throw new Error("Unexpected CSV response");
  return data;
}

export function useLedgerAccounts(loc: string, includeInactive = false) {
  return useQuery({
    queryKey: ledgerKeys.accounts(loc, includeInactive),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/accounting/ledger/accounts", {
          params: { ...path(loc), query: { include_inactive: includeInactive } },
        }),
      ),
  });
}

export function useCreateLedgerAccount(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["LedgerAccountCreateRequest"]) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/accounting/ledger/accounts", { params: path(loc), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ledgerKeys.all(loc) }),
  });
}

export function useUpdateLedgerAccount(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: Schemas["PatchedLedgerAccountPatchRequest"] }) =>
      unwrap(
        await api.PATCH("/api/v1/locations/{location_id}/accounting/ledger/accounts/{account_id}", {
          params: { path: { location_id: loc, account_id: id } },
          body,
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ledgerKeys.all(loc) }),
  });
}

export function useLedgerEntries(loc: string, filters: EntryFilters) {
  return useQuery({
    queryKey: ledgerKeys.entries(loc, filters),
    placeholderData: (previous) => previous,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/accounting/ledger/entries", {
          params: {
            ...path(loc),
            query: {
              start: filters.start || undefined,
              end: filters.end || undefined,
              source: filters.source,
              page: filters.page,
              page_size: filters.pageSize,
            },
          },
        }),
      ),
  });
}

export function useLedgerEntry(loc: string, id: string | null) {
  return useQuery({
    queryKey: ledgerKeys.entry(loc, id ?? ""),
    enabled: id !== null,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/accounting/ledger/entries/{entry_id}", {
          params: { path: { location_id: loc, entry_id: id ?? "" } },
        }),
      ),
  });
}

/** A hand-written entry. The Idempotency-Key header is added by the client for every write. */
export function usePostLedgerEntry(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: LedgerManualEntry) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/accounting/ledger/entries", { params: path(loc), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ledgerKeys.all(loc) }),
  });
}

export function useReverseLedgerEntry(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, memo, entryDate }: { id: string; memo: string; entryDate?: string }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/accounting/ledger/entries/{entry_id}/reverse", {
          params: { path: { location_id: loc, entry_id: id } },
          body: { memo, ...(entryDate ? { entry_date: entryDate } : {}) },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ledgerKeys.all(loc) }),
  });
}

export function useLedgerPeriod(loc: string) {
  return useQuery({
    queryKey: ledgerKeys.period(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/accounting/ledger/periods", { params: path(loc) })),
  });
}

export function useLockLedgerPeriod(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (through: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/accounting/ledger/periods/lock", {
          params: path(loc),
          body: { through },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ledgerKeys.period(loc) }),
  });
}

/** ``through`` = reopen back to that earlier date; omitted = reopen everything. */
export function useUnlockLedgerPeriod(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (through?: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/accounting/ledger/periods/unlock", {
          params: path(loc),
          body: { through: through ?? null },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ledgerKeys.period(loc) }),
  });
}

export function usePostLedgerDay(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (businessDay: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/accounting/ledger/post-day", {
          params: path(loc),
          body: { business_day: businessDay },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ledgerKeys.all(loc) }),
  });
}

export function useLedgerProfitLoss(loc: string, range: Range, enabled = true) {
  return useQuery({
    queryKey: ledgerKeys.pnl(loc, range),
    enabled,
    queryFn: async () =>
      json(
        unwrap(
          await api.GET("/api/v1/locations/{location_id}/accounting/ledger/reports/profit-loss", {
            params: { ...path(loc), query: range },
          }),
        ),
      ),
  });
}

/** One profit and loss per range (the Overview's months), sharing the single-report cache keys. */
export function useLedgerMonthlyProfitLoss(loc: string, ranges: readonly Range[]) {
  return useQueries({
    queries: ranges.map((range) => ({
      queryKey: ledgerKeys.pnl(loc, range),
      queryFn: async () =>
        json(
          unwrap(
            await api.GET("/api/v1/locations/{location_id}/accounting/ledger/reports/profit-loss", {
              params: { ...path(loc), query: range },
            }),
          ),
        ),
    })),
  });
}

export function useLedgerBalanceSheet(loc: string, asOf: string, enabled = true) {
  return useQuery({
    queryKey: ledgerKeys.balanceSheet(loc, asOf),
    enabled,
    queryFn: async () =>
      json(
        unwrap(
          await api.GET("/api/v1/locations/{location_id}/accounting/ledger/reports/balance-sheet", {
            params: { ...path(loc), query: { as_of: asOf } },
          }),
        ),
      ),
  });
}

export function useLedgerTrialBalance(loc: string, asOf: string, enabled = true) {
  return useQuery({
    queryKey: ledgerKeys.trialBalance(loc, asOf),
    enabled,
    queryFn: async () =>
      json(
        unwrap(
          await api.GET("/api/v1/locations/{location_id}/accounting/ledger/reports/trial-balance", {
            params: { ...path(loc), query: { as_of: asOf } },
          }),
        ),
      ),
  });
}

export function useLedgerGeneralLedger(loc: string, account: string, range: Range, page: number) {
  return useQuery({
    queryKey: ledgerKeys.generalLedger(loc, account, range, page),
    enabled: account !== "",
    placeholderData: (previous) => previous,
    queryFn: async () =>
      json(
        unwrap(
          await api.GET("/api/v1/locations/{location_id}/accounting/ledger/reports/general-ledger", {
            params: { ...path(loc), query: { account, ...range, page, page_size: 50 } },
          }),
        ),
      ),
  });
}

export type LedgerExport =
  | { report: "profit-loss"; range: Range }
  | { report: "balance-sheet"; asOf: string }
  | { report: "trial-balance"; asOf: string }
  | { report: "general-ledger"; account: string; range: Range };

/** Downloads a ledger report as CSV (``?export=csv``) through the typed client. */
export function useLedgerDownload(loc: string) {
  return useMutation({
    mutationFn: async (target: LedgerExport) => {
      let blob: unknown;
      let filename: string;
      switch (target.report) {
        case "profit-loss":
          blob = unwrap(
            await api.GET("/api/v1/locations/{location_id}/accounting/ledger/reports/profit-loss", {
              params: { ...path(loc), query: { ...target.range, export: "csv" } },
              parseAs: "blob",
            }),
          );
          filename = `profit-loss-${target.range.start}-${target.range.end}.csv`;
          break;
        case "balance-sheet":
          blob = unwrap(
            await api.GET("/api/v1/locations/{location_id}/accounting/ledger/reports/balance-sheet", {
              params: { ...path(loc), query: { as_of: target.asOf, export: "csv" } },
              parseAs: "blob",
            }),
          );
          filename = `balance-sheet-${target.asOf}.csv`;
          break;
        case "trial-balance":
          blob = unwrap(
            await api.GET("/api/v1/locations/{location_id}/accounting/ledger/reports/trial-balance", {
              params: { ...path(loc), query: { as_of: target.asOf, export: "csv" } },
              parseAs: "blob",
            }),
          );
          filename = `trial-balance-${target.asOf}.csv`;
          break;
        case "general-ledger":
          blob = unwrap(
            await api.GET("/api/v1/locations/{location_id}/accounting/ledger/reports/general-ledger", {
              params: { ...path(loc), query: { account: target.account, ...target.range, export: "csv" } },
              parseAs: "blob",
            }),
          );
          filename = `general-ledger-${target.range.start}-${target.range.end}.csv`;
          break;
      }
      saveBlob(blob as Blob, filename);
      return filename;
    },
  });
}
