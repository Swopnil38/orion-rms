"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";

export type PartnerConnection = Schemas["PartnerConnection"];
export type PartnerProvider = Schemas["PartnerProviderEnum"];
export type PartnerConnectionCreate = Schemas["ConnectionCreateRequest"];
export type PartnerConnectionUpdate = Schemas["PatchedConnectionUpdateRequest"];
export type PartnerMapping = Schemas["Mapping"];
export type PartnerJob = Schemas["Job"];
export type PartnerJobStatus = Schemas["JobStatusEnum"];
export type PartnerJobKind = Schemas["JobKindEnum"];
export type DeliveryOrder = Schemas["DeliveryOrder"];
export type DeliveryOrderStatus = Schemas["DeliveryOrderStatusEnum"];
export type DeliveryAction = Schemas["DeliveryActionActionEnum"];
export type GoogleBooking = Schemas["GoogleBooking"];

export const DELIVERY_PROVIDERS: readonly PartnerProvider[] = ["ubereats", "doordash"];

export const partnerKeys = {
  all: (loc: string) => ["locations", loc, "partners"] as const,
  connections: (loc: string) => ["locations", loc, "partners", "connections"] as const,
  mappings: (loc: string, unmapped: boolean) => ["locations", loc, "partners", "mappings", { unmapped }] as const,
  orders: (loc: string) => ["locations", loc, "partners", "delivery-orders"] as const,
  jobs: (loc: string, status: string) => ["locations", loc, "partners", "jobs", { status }] as const,
  bookings: (loc: string) => ["locations", loc, "partners", "google-bookings"] as const,
};

const path = (loc: string) => ({ path: { location_id: loc } });

export function usePartnerConnections(loc: string) {
  return useQuery({
    queryKey: partnerKeys.connections(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/partners/connections", { params: path(loc) })),
  });
}

export function useCreatePartnerConnection(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: PartnerConnectionCreate) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/partners/connections", { params: path(loc), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: partnerKeys.all(loc) }),
  });
}

/** Credentials are write-only: the response only says whether any are stored. */
export function useUpdatePartnerConnection(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: PartnerConnectionUpdate }) =>
      unwrap(
        await api.PATCH("/api/v1/locations/{location_id}/partners/connections/{connection_id}", {
          params: { path: { location_id: loc, connection_id: id } },
          body,
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: partnerKeys.all(loc) }),
  });
}

export function useSyncPartnerMenu(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/partners/connections/{connection_id}/sync", {
          params: { path: { location_id: loc, connection_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: partnerKeys.all(loc) }),
  });
}

export function usePartnerMappings(loc: string, unmappedOnly: boolean) {
  return useQuery({
    queryKey: partnerKeys.mappings(loc, unmappedOnly),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/partners/mappings", {
          params: { path: { location_id: loc }, query: unmappedOnly ? { unmapped: true } : {} },
        }),
      ),
  });
}

export function useSetPartnerMapping(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, itemId, optionId }: { id: string; itemId: string | null; optionId: string | null }) =>
      unwrap(
        await api.PATCH("/api/v1/locations/{location_id}/partners/mappings/{mapping_id}", {
          params: { path: { location_id: loc, mapping_id: id } },
          body: { item_id: itemId, option_id: optionId },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: partnerKeys.all(loc) }),
  });
}

/** New delivery orders arrive by webhook, so the list refreshes itself while it is open. */
export function useDeliveryOrders(loc: string) {
  return useQuery({
    queryKey: partnerKeys.orders(loc),
    refetchInterval: 15_000,
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/partners/delivery-orders", { params: path(loc) })),
  });
}

/** Accept, reject (with a reason), or tell the provider the food is ready or picked up. */
export function useDeliveryOrderAction(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, action, reason = "" }: { id: string; action: DeliveryAction; reason?: string }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/partners/delivery-orders/{order_id}/actions", {
          params: { path: { location_id: loc, order_id: id } },
          body: { action, reason },
        }),
      ),
    onSettled: () => qc.invalidateQueries({ queryKey: partnerKeys.orders(loc) }),
  });
}

export function usePartnerJobs(loc: string, status: string) {
  return useQuery({
    queryKey: partnerKeys.jobs(loc, status),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/partners/jobs", {
          params: { path: { location_id: loc }, query: status ? { status } : {} },
        }),
      ),
  });
}

export function useRetryPartnerJob(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (jobId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/partners/jobs/{job_id}/retry", {
          params: { path: { location_id: loc, job_id: jobId } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: partnerKeys.all(loc) }),
  });
}

export function useGoogleBookings(loc: string) {
  return useQuery({
    queryKey: partnerKeys.bookings(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/partners/google-bookings", { params: path(loc) })),
  });
}
