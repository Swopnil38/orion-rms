"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";

export type AccountingConnection = Schemas["Connection"];
export type AccountingProvider = Schemas["ConnectWriteProviderEnum"];
export type ExternalAccount = Schemas["ExternalAccount"];
export type MappingRow = Schemas["MappingRow"];
export type JournalPreview = Schemas["JournalPreview"];
export type JournalLine = Schemas["JournalLine"];
export type JournalSync = Schemas["Sync"];
export type JournalSyncDetail = Schemas["SyncDetail"];
export type JournalSyncStatus = Schemas["JournalSyncStatusEnum"];
export type ReconRow = Schemas["ReconRow"];

export const ACCOUNTING_PROVIDERS: readonly AccountingProvider[] = ["qbo", "xero"];

export const accountingKeys = {
  all: (loc: string) => ["locations", loc, "accounting"] as const,
  connection: (loc: string) => ["locations", loc, "accounting", "connection"] as const,
  accounts: (loc: string) => ["locations", loc, "accounting", "accounts"] as const,
  mapping: (loc: string) => ["locations", loc, "accounting", "mapping"] as const,
  preview: (loc: string, day: string) => ["locations", loc, "accounting", "preview", day] as const,
  syncs: (loc: string) => ["locations", loc, "accounting", "syncs"] as const,
  sync: (loc: string, id: string) => ["locations", loc, "accounting", "syncs", "detail", id] as const,
  recon: (loc: string, start: string, end: string) => ["locations", loc, "accounting", "recon", start, end] as const,
};

const path = (loc: string) => ({ path: { location_id: loc } });

export function useAccountingConnection(loc: string) {
  return useQuery({
    queryKey: accountingKeys.connection(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/accounting/connection", { params: path(loc) })),
  });
}

/** Where to send the owner to sign in at the provider; ``state`` must come back with the code. */
export function useAuthorizeUrl(loc: string) {
  return useMutation({
    mutationFn: async (provider: AccountingProvider) =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/accounting/authorize-url", {
          params: { path: { location_id: loc }, query: { provider } },
        }),
      ),
  });
}

export function useConnectAccounting(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: Schemas["ConnectWriteRequest"]) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/accounting/connection", { params: path(loc), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: accountingKeys.all(loc) }),
  });
}

export function useDisconnectAccounting(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      unwrap(await api.DELETE("/api/v1/locations/{location_id}/accounting/connection", { params: path(loc) })),
    onSuccess: () => qc.invalidateQueries({ queryKey: accountingKeys.all(loc) }),
  });
}

export function useExternalAccounts(loc: string, enabled: boolean) {
  return useQuery({
    queryKey: accountingKeys.accounts(loc),
    enabled,
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/accounting/accounts", { params: path(loc) })),
  });
}

export function useAccountingMapping(loc: string) {
  return useQuery({
    queryKey: accountingKeys.mapping(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/accounting/mapping", { params: path(loc) })),
  });
}

export function useSaveAccountingMapping(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (entries: { key: string; account_id: string }[]) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/accounting/mapping", { params: path(loc), body: { entries } }),
      ),
    onSuccess: (rows) => {
      qc.setQueryData(accountingKeys.mapping(loc), rows);
      return qc.invalidateQueries({ queryKey: accountingKeys.all(loc) });
    },
  });
}

export function useJournalPreview(loc: string, day: string) {
  return useQuery({
    queryKey: accountingKeys.preview(loc, day),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/accounting/journal-preview", {
          params: { path: { location_id: loc }, query: { business_day: day } },
        }),
      ),
  });
}

export function useJournalSyncs(loc: string) {
  return useQuery({
    queryKey: accountingKeys.syncs(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/accounting/syncs", { params: path(loc) })),
  });
}

export function useJournalSync(loc: string, id: string | null) {
  return useQuery({
    queryKey: accountingKeys.sync(loc, id ?? ""),
    enabled: id !== null,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/accounting/syncs/{sync_id}", {
          params: { path: { location_id: loc, sync_id: id ?? "" } },
        }),
      ),
  });
}

/** Push (or re-push) one business day to the books. */
export function usePushDay(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (businessDay: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/accounting/syncs", {
          params: path(loc),
          body: { business_day: businessDay },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: accountingKeys.all(loc) }),
  });
}

export function useRetrySync(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (syncId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/accounting/syncs/{sync_id}/retry", {
          params: { path: { location_id: loc, sync_id: syncId } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: accountingKeys.all(loc) }),
  });
}

export function useReconciliation(loc: string, start: string, end: string, enabled = true) {
  return useQuery({
    queryKey: accountingKeys.recon(loc, start, end),
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/accounting/reconciliation", {
          params: { path: { location_id: loc }, query: { start, end } },
        }),
      ),
  });
}
