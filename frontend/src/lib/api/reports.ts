"use client";

import { useMutation, useQuery } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";

export type EndOfDay = Schemas["EndOfDay"];
export type SalesRow = Schemas["SalesRow"];
export type Dashboard = Schemas["Dashboard"];
export type Snapshot = Schemas["Snapshot"];
export type Trend = Schemas["Trend"];
export type ShiftReport = Schemas["ShiftReport"];
export type TipPool = Schemas["TipPool"];

export const EOD_SECTIONS = ["summary", "category", "item", "server", "channel", "tender", "voids", "drawers"] as const;
export type EodSection = (typeof EOD_SECTIONS)[number];
export const PAYROLL_PRESETS = ["generic", "gusto", "adp"] as const;
export type PayrollPreset = (typeof PAYROLL_PRESETS)[number];

/** Live dashboard refresh interval (FIN-02). */
export const DASHBOARD_REFRESH_MS = 30_000;

export const reportKeys = {
  eod: (loc: string, day: string) => ["locations", loc, "reports", "eod", day] as const,
  dashboard: (loc: string) => ["locations", loc, "reports", "dashboard"] as const,
  trend: (loc: string, days: number) => ["locations", loc, "reports", "trend", days] as const,
  shift: (loc: string, day: string, userId: number | null) =>
    ["locations", loc, "reports", "shift", day, userId] as const,
  tips: (loc: string, week: string) => ["locations", loc, "reports", "tips", week] as const,
};

/** Hands a downloaded file to the browser's save flow. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1_000);
}

export function useEndOfDay(loc: string, day: string) {
  return useQuery({
    queryKey: reportKeys.eod(loc, day),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/reports/eod", {
          params: { path: { location_id: loc }, query: { day } },
        }),
      ),
  });
}

export function useDashboard(loc: string, enabled = true) {
  return useQuery({
    queryKey: reportKeys.dashboard(loc),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/reports/dashboard", {
          params: { path: { location_id: loc } },
        }),
      ),
    refetchInterval: DASHBOARD_REFRESH_MS,
    refetchIntervalInBackground: false,
    enabled,
  });
}

/** Daily sales for the last ``days`` business days plus today by hour and channel. */
export function useTrend(loc: string, days = 14, enabled = true) {
  return useQuery({
    queryKey: reportKeys.trend(loc, days),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/reports/trend", {
          params: { path: { location_id: loc }, query: { days } },
        }),
      ),
    refetchInterval: DASHBOARD_REFRESH_MS,
    refetchIntervalInBackground: false,
    enabled,
  });
}

/** Someone's shift report; ``userId`` null means the signed-in user's own (J-04 close). */
export function useShiftReport(loc: string, day: string, userId: number | null, enabled = true) {
  return useQuery({
    queryKey: reportKeys.shift(loc, day, userId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/reports/shift", {
          params: { path: { location_id: loc }, query: userId === null ? { day } : { day, user_id: userId } },
        }),
      ),
    enabled,
  });
}

export function useTipPool(loc: string, week: string) {
  return useQuery({
    queryKey: reportKeys.tips(loc, week),
    queryFn: async (): Promise<TipPool> => {
      const data = unwrap(
        await api.GET("/api/v1/locations/{location_id}/reports/tips", {
          params: { path: { location_id: loc }, query: { week } },
        }),
      );
      // The same endpoint serves CSV with ?export=csv; without it the body is always JSON.
      if (typeof data === "string") throw new Error("Unexpected CSV response");
      return data;
    },
  });
}

export type ReportDownload =
  | { kind: "eod-csv"; day: string; section: EodSection }
  | { kind: "eod-pdf"; day: string }
  | { kind: "tips-csv"; week: string }
  | { kind: "payroll-csv"; week: string; preset: PayrollPreset };

/** Fetches an export through the typed client and saves it (FIN-03, STF-06). */
export function useReportDownload(loc: string) {
  return useMutation({
    mutationFn: async (target: ReportDownload) => {
      const path = { location_id: loc };
      let blob: Blob;
      let filename: string;
      switch (target.kind) {
        case "eod-csv":
          blob = unwrap(
            await api.GET("/api/v1/locations/{location_id}/reports/eod.csv", {
              params: { path, query: { day: target.day, section: target.section } },
              parseAs: "blob",
            }),
          );
          filename = `eod-${target.day}-${target.section}.csv`;
          break;
        case "eod-pdf":
          blob = unwrap(
            await api.GET("/api/v1/locations/{location_id}/reports/eod.pdf", {
              params: { path, query: { day: target.day } },
              parseAs: "blob",
            }),
          );
          filename = `eod-${target.day}.pdf`;
          break;
        case "tips-csv":
          blob = unwrap(
            await api.GET("/api/v1/locations/{location_id}/reports/tips", {
              params: { path, query: { week: target.week, export: "csv" } },
              parseAs: "blob",
            }),
          );
          filename = `tips-${target.week}.csv`;
          break;
        case "payroll-csv":
          blob = unwrap(
            await api.GET("/api/v1/locations/{location_id}/reports/payroll.csv", {
              params: { path, query: { week: target.week, preset: target.preset } },
              parseAs: "blob",
            }),
          );
          filename = `payroll-${target.week}-${target.preset}.csv`;
          break;
      }
      saveBlob(blob, filename);
      return filename;
    },
  });
}
