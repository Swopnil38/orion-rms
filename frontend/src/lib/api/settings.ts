"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";
import { queryKeys } from "./hooks";

export type LocationProfileWrite = Schemas["PatchedLocationUpdateRequest"];
export type TaxCategory = Schemas["TaxCategory"];
export type OrderSettings = Schemas["OrderSettings"];
export type Discount = Schemas["Discount"];
export type DiscountWrite = Schemas["DiscountRequest"];
export type DiscountKind = Schemas["DiscountKindEnum"];
export type ReasonCode = Schemas["ReasonCode"];
export type ReasonKind = Schemas["ReasonKindEnum"];
export type KitchenStation = Schemas["Station"];
export type StationRoute = Schemas["RoutesEnum"];
export type CashDrawer = Schemas["Drawer"];

export const REASON_KINDS: readonly ReasonKind[] = ["void", "comp", "discount", "refund", "pay_out"];
export const STATION_ROUTES: readonly StationRoute[] = ["grill", "fry", "saute", "cold", "pastry", "bar"];

export const settingsKeys = {
  taxCategories: (locationId: string) => ["locations", locationId, "menu", "tax-categories"] as const,
  orderSettings: (locationId: string) => ["locations", locationId, "settings", "orders"] as const,
  discounts: (locationId: string) => ["locations", locationId, "settings", "discounts"] as const,
  reasonCodes: (locationId: string) => ["locations", locationId, "settings", "reason-codes"] as const,
  stations: (locationId: string) => ["locations", locationId, "settings", "stations"] as const,
  drawers: (locationId: string) => ["locations", locationId, "settings", "drawers"] as const,
};

const path = (locationId: string) => ({ params: { path: { location_id: locationId } } });

// --- Tax categories and rates (POS-06) ----------------------------------------------------------

export function useTaxCategories(locationId: string) {
  return useQuery({
    queryKey: settingsKeys.taxCategories(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/menu/tax-categories", path(locationId))),
  });
}

export function useSaveTaxCategory(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, name, rate_bp }: { id?: string; name: string; rate_bp: number }) =>
      id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/menu/tax-categories/{tax_category_id}", {
              params: { path: { location_id: locationId, tax_category_id: id } },
              body: { name, rate_bp },
            }),
          )
        : unwrap(
            await api.POST("/api/v1/locations/{location_id}/menu/tax-categories", {
              ...path(locationId),
              body: { name, rate_bp },
            }),
          ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: settingsKeys.taxCategories(locationId) }),
  });
}

// --- Order settings (POS-04, POS-05, POS-06) ----------------------------------------------------

export function useOrderSettings(locationId: string) {
  return useQuery({
    queryKey: settingsKeys.orderSettings(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/orders/settings", path(locationId))),
  });
}

export function useSaveOrderSettings(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: OrderSettings) =>
      unwrap(await api.PUT("/api/v1/locations/{location_id}/orders/settings", { ...path(locationId), body })),
    onSuccess: (data) => queryClient.setQueryData(settingsKeys.orderSettings(locationId), data),
  });
}

// --- Discounts and reason codes (POS-05) --------------------------------------------------------

export function useDiscounts(locationId: string) {
  return useQuery({
    queryKey: settingsKeys.discounts(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/discounts", path(locationId))),
  });
}

export function useSaveDiscount(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: DiscountWrite }) =>
      id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/discounts/{discount_id}", {
              params: { path: { location_id: locationId, discount_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/discounts", { ...path(locationId), body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: settingsKeys.discounts(locationId) }),
  });
}

export function useReasonCodes(locationId: string) {
  return useQuery({
    queryKey: settingsKeys.reasonCodes(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/reason-codes", path(locationId))),
  });
}

export function useSaveReasonCode(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: { kind: ReasonKind; label: string; is_active: boolean } }) =>
      id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/reason-codes/{reason_id}", {
              params: { path: { location_id: locationId, reason_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/reason-codes", { ...path(locationId), body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: settingsKeys.reasonCodes(locationId) }),
  });
}

// --- Kitchen stations and routing (KDS-01, KDS-03) ----------------------------------------------

export function useKitchenStations(locationId: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: settingsKeys.stations(locationId),
    enabled,
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/kitchen/stations", path(locationId))),
  });
}

export function useSaveKitchenStation(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id?: string; body: Omit<KitchenStation, "id"> }) =>
      id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/kitchen/stations/{station_id}", {
              params: { path: { location_id: locationId, station_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/kitchen/stations", { ...path(locationId), body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: settingsKeys.stations(locationId) }),
  });
}

// --- Cash drawers (POS-08) ----------------------------------------------------------------------

export function useCashDrawers(locationId: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: settingsKeys.drawers(locationId),
    enabled,
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/drawers", path(locationId))),
  });
}

export function useCreateCashDrawer(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (name: string) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/drawers", { ...path(locationId), body: { name } })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: settingsKeys.drawers(locationId) }),
  });
}

// --- Location profile (PLT-01) ------------------------------------------------------------------

/** Edits the location's name, timezone, currency, business-day cutoff and contact details. */
export function useUpdateLocationProfile(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: LocationProfileWrite) =>
      unwrap(await api.PATCH("/api/v1/locations/{location_id}", { ...path(locationId), body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.session }),
  });
}
