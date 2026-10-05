"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";
import { intelligenceKeys } from "./intelligence";

/** AI-SAGE: the menu engineering matrix (MNU-06) and upsell suggestions (POS-10). */

export type MenuMatrix = Schemas["Matrix"];
export type MatrixRow = Schemas["MatrixRow"];
export type Quadrant = "star" | "plowhorse" | "puzzle" | "dog";
export type UpsellSuggestion = Schemas["Suggestion"];

export const sageKeys = {
  matrix: (loc: string) => ["locations", loc, "sage", "matrix"] as const,
  upsellSettings: (loc: string) => ["locations", loc, "sage", "upsell-settings"] as const,
  upsell: (loc: string, itemIds: string) => ["pos", loc, "upsell", itemIds] as const,
};

const path = (loc: string) => ({ params: { path: { location_id: loc } } });

export function useMenuMatrix(loc: string) {
  return useQuery({
    queryKey: sageKeys.matrix(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/menu/engineering", path(loc))),
  });
}

/** Asks ORION for a new description; it lands in the alerts feed as a recommendation, nothing changes yet. */
export function useDraftDescription(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (itemId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/menu/items/{item_id}/description-draft", {
          params: { path: { location_id: loc, item_id: itemId } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: intelligenceKeys.all(loc) }),
  });
}

export function useUpsellSettings(loc: string) {
  return useQuery({
    queryKey: sageKeys.upsellSettings(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/menu/upsell-settings", path(loc))),
  });
}

export function useSaveUpsellSettings(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (upsellEnabled: boolean) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/menu/upsell-settings", {
          ...path(loc),
          body: { upsell_enabled: upsellEnabled },
        }),
      ),
    onSuccess: (data) => queryClient.setQueryData(sageKeys.upsellSettings(loc), data),
  });
}

/** POS-10: "goes well with" for what is on the check. Online only; the POS works without it. */
export function useUpsell(loc: string, itemIds: readonly string[], enabled: boolean) {
  const ids = [...new Set(itemIds)].sort().join(",");
  return useQuery({
    queryKey: sageKeys.upsell(loc, ids),
    enabled: enabled && ids.length > 0,
    staleTime: 60_000,
    retry: false,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/menu/upsell", {
          params: { path: { location_id: loc }, query: { item_ids: ids } },
        }),
      ),
  });
}

/** Counts a tapped suggestion toward the acceptance rate. Best effort: never blocks the order. */
export function recordUpsellAccepted(loc: string, v: { checkId: string; itemId: string; suggestedItemId: string }) {
  void api
    .POST("/api/v1/locations/{location_id}/menu/upsell/accepted", {
      ...path(loc),
      body: { check_id: v.checkId, item_id: v.itemId, suggested_item_id: v.suggestedItemId },
    })
    .catch(() => undefined);
}
