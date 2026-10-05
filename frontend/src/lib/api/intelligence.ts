"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { cursorFrom } from "./audit";
import { api, unwrap, type Schemas } from "./client";

/** The intelligence layer: alerts feed (PLT-07), ATLAS forecast, and the NEXUS and HOST read models. */

export type Recommendation = Schemas["Recommendation"];
export type AlertStatus = "open" | "snoozed" | "approved" | "dismissed" | "expired" | "all";
export type AlertSeverity = "info" | "warning" | "critical";
export type Forecast = Schemas["Forecast"];
export type TableSuggestions = Schemas["Suggestions"];
export type WaitEta = Schemas["WaitEta"];
export type NoShowRisk = Schemas["NoShowRisk"];

/** The domains the feed can be filtered by (product names, Architecture §4). */
export const ALERT_DOMAINS = ["atlas", "nexus", "host", "sage", "vanguard", "pulse", "vault"] as const;
export type AlertDomain = (typeof ALERT_DOMAINS)[number];

/** How often the feed and summary refresh on their own. */
export const ALERTS_REFRESH_MS = 60_000;
/** Waitlist ETAs move with the clock, so they refresh faster. */
export const ETA_REFRESH_MS = 30_000;

export interface AlertFilters {
  status?: AlertStatus;
  domain?: string;
  severity?: AlertSeverity;
}

export const intelligenceKeys = {
  all: (loc: string) => ["locations", loc, "intelligence"] as const,
  alerts: (loc: string, filters: AlertFilters) => ["locations", loc, "intelligence", "alerts", filters] as const,
  summary: (loc: string) => ["locations", loc, "intelligence", "summary"] as const,
  forecast: (loc: string, day: string) => ["locations", loc, "intelligence", "forecast", day] as const,
  suggest: (loc: string, party: number) => ["locations", loc, "intelligence", "suggest", party] as const,
  eta: (loc: string) => ["locations", loc, "intelligence", "eta"] as const,
  risk: (loc: string, day: string) => ["locations", loc, "intelligence", "risk", day] as const,
  turns: (loc: string) => ["locations", loc, "intelligence", "turns"] as const,
};

const path = (loc: string) => ({ params: { path: { location_id: loc } } });

export function useAlerts(loc: string, filters: AlertFilters, enabled = true) {
  return useInfiniteQuery({
    queryKey: intelligenceKeys.alerts(loc, filters),
    enabled,
    refetchInterval: ALERTS_REFRESH_MS,
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam }) =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/alerts", {
          params: {
            path: { location_id: loc },
            query: {
              status: filters.status ?? "open",
              domain: filters.domain,
              severity: filters.severity,
              ...(pageParam ? { cursor: pageParam } : {}),
            },
          },
        }),
      ),
    getNextPageParam: (page) => cursorFrom(page.next),
  });
}

export function useAlertSummary(loc: string, enabled = true) {
  return useQuery({
    queryKey: intelligenceKeys.summary(loc),
    enabled,
    refetchInterval: ALERTS_REFRESH_MS,
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/alerts/summary", path(loc))),
  });
}

export type AlertAction =
  | { action: "approve"; id: string; payload?: unknown }
  | { action: "dismiss"; id: string; feedback: string }
  | { action: "snooze"; id: string; until: string };

/**
 * Approve, dismiss or snooze one recommendation. Approving runs a real action as the approver
 * (a draft purchase order, draft shifts, a fired course), so the lists it touches are refreshed.
 */
export function useAlertAction(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (input: AlertAction) => {
      const params = { path: { location_id: loc, rec_id: input.id } };
      if (input.action === "approve") {
        const body = input.payload === undefined ? {} : { payload: input.payload };
        return unwrap(await api.POST("/api/v1/locations/{location_id}/alerts/{rec_id}/approve", { params, body }));
      }
      if (input.action === "dismiss") {
        return unwrap(
          await api.POST("/api/v1/locations/{location_id}/alerts/{rec_id}/dismiss", {
            params,
            body: { feedback: input.feedback },
          }),
        );
      }
      return unwrap(
        await api.POST("/api/v1/locations/{location_id}/alerts/{rec_id}/snooze", {
          params,
          body: { until: input.until },
        }),
      );
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: intelligenceKeys.all(loc) });
      void queryClient.invalidateQueries({ queryKey: ["locations", loc, "inventory"] });
      void queryClient.invalidateQueries({ queryKey: ["locations", loc, "staff"] });
    },
  });
}

export function useForecast(loc: string, day: string) {
  return useQuery({
    queryKey: intelligenceKeys.forecast(loc, day),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/forecast", {
          params: { path: { location_id: loc }, query: { day } },
        }),
      ),
  });
}

/** Ranked tables for a party seated now (AI-HOST). */
export function useTableSuggestions(loc: string, partySize: number, enabled = true) {
  return useQuery({
    queryKey: intelligenceKeys.suggest(loc, partySize),
    enabled,
    staleTime: 15_000,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/floor/suggest-table", {
          params: { path: { location_id: loc }, query: { party_size: partySize } },
        }),
      ),
  });
}

export function useTurnTimes(loc: string, enabled = true) {
  return useQuery({
    queryKey: intelligenceKeys.turns(loc),
    enabled,
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/floor/turn-times", path(loc))),
  });
}

export function useWaitlistEta(loc: string, enabled = true) {
  return useQuery({
    queryKey: intelligenceKeys.eta(loc),
    enabled,
    refetchInterval: ETA_REFRESH_MS,
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/waitlist/eta", path(loc))),
  });
}

export function useNoShowRisk(loc: string, day: string | undefined, enabled = true) {
  return useQuery({
    queryKey: intelligenceKeys.risk(loc, day ?? "today"),
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/reservations/no-show-risk", {
          params: { path: { location_id: loc }, query: day ? { day } : {} },
        }),
      ),
  });
}
