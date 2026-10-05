"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";

export type ApiKey = Schemas["ApiKey"];
export type ApiKeyCreated = Schemas["ApiKeyCreated"];
export type ApiKeyWrite = Schemas["ApiKeyWriteRequest"];
export type ApiScope = Schemas["ScopesEnum"];
export type WebhookEndpoint = Schemas["Endpoint"];
export type WebhookEndpointCreated = Schemas["EndpointCreated"];
export type WebhookEndpointWrite = Schemas["EndpointWriteRequest"];
export type WebhookEndpointPatch = Schemas["PatchedEndpointPatchRequest"];
export type WebhookEventType = Schemas["EventTypesEnum"];
export type WebhookDelivery = Schemas["Delivery"];
export type WebhookDeliveryDetail = Schemas["DeliveryDetail"];
export type WebhookDeliveryStatus = Schemas["WebhookDeliveryStatusEnum"];

/** Mirrors the server's allow-lists; the server validates them again. */
export const API_SCOPES: readonly ApiScope[] = ["menu:read", "checks:read", "sales:read", "inventory:read"];
export const WEBHOOK_EVENT_TYPES: readonly WebhookEventType[] = [
  "check.closed",
  "payment.succeeded",
  "payment.refunded",
  "menu.item_availability_changed",
  "inventory.stock_low",
];
export const WEBHOOK_DELIVERY_STATUSES: readonly WebhookDeliveryStatus[] = ["pending", "delivered", "failed", "dead"];

export const integrationKeys = {
  apiKeys: (loc: string) => ["locations", loc, "integrations", "api-keys"] as const,
  endpoints: (loc: string) => ["locations", loc, "integrations", "webhook-endpoints"] as const,
  deliveries: (loc: string, endpointId: string, status: string) =>
    ["locations", loc, "integrations", "webhook-deliveries", { endpointId, status }] as const,
  deliveriesAll: (loc: string) => ["locations", loc, "integrations", "webhook-deliveries"] as const,
  delivery: (loc: string, id: string) =>
    ["locations", loc, "integrations", "webhook-deliveries", "detail", id] as const,
};

const path = (loc: string) => ({ path: { location_id: loc } });

export function useApiKeys(loc: string) {
  return useQuery({
    queryKey: integrationKeys.apiKeys(loc),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/api-keys", { params: path(loc) })),
  });
}

/**
 * The plaintext key is in this mutation's result only: it is never put in the query cache, and the
 * list refetches to show the new key's prefix.
 */
export function useCreateApiKey(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: ApiKeyWrite) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/api-keys", { params: path(loc), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: integrationKeys.apiKeys(loc) }),
  });
}

export function useRevokeApiKey(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (keyId: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/api-keys/{key_id}", {
          params: { path: { location_id: loc, key_id: keyId } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: integrationKeys.apiKeys(loc) }),
  });
}

export function useWebhookEndpoints(loc: string) {
  return useQuery({
    queryKey: integrationKeys.endpoints(loc),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/webhook-endpoints", { params: path(loc) })),
  });
}

/** Like API keys, the signing secret is only in the result of the create / rotate call. */
export function useCreateWebhookEndpoint(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: WebhookEndpointWrite) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/webhook-endpoints", { params: path(loc), body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: integrationKeys.endpoints(loc) }),
  });
}

export function useUpdateWebhookEndpoint(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: WebhookEndpointPatch }) =>
      unwrap(
        await api.PATCH("/api/v1/locations/{location_id}/webhook-endpoints/{endpoint_id}", {
          params: { path: { location_id: loc, endpoint_id: id } },
          body,
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: integrationKeys.endpoints(loc) }),
  });
}

export function useDeleteWebhookEndpoint(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.DELETE("/api/v1/locations/{location_id}/webhook-endpoints/{endpoint_id}", {
          params: { path: { location_id: loc, endpoint_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: integrationKeys.endpoints(loc) }),
  });
}

export function useRotateWebhookSecret(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/webhook-endpoints/{endpoint_id}/rotate-secret", {
          params: { path: { location_id: loc, endpoint_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: integrationKeys.endpoints(loc) }),
  });
}

export function useTestWebhookEndpoint(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/webhook-endpoints/{endpoint_id}/test", {
          params: { path: { location_id: loc, endpoint_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: integrationKeys.deliveriesAll(loc) }),
  });
}

export function useWebhookDeliveries(loc: string, endpointId: string, status: string) {
  return useQuery({
    queryKey: integrationKeys.deliveries(loc, endpointId, status),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/webhook-deliveries", {
          params: {
            path: { location_id: loc },
            query: { ...(endpointId ? { endpoint: endpointId } : {}), ...(status ? { status } : {}) },
          },
        }),
      ),
  });
}

export function useWebhookDelivery(loc: string, id: string | null) {
  return useQuery({
    queryKey: integrationKeys.delivery(loc, id ?? ""),
    enabled: id !== null,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/webhook-deliveries/{delivery_id}", {
          params: { path: { location_id: loc, delivery_id: id ?? "" } },
        }),
      ),
  });
}

export function useRedeliverWebhook(loc: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/webhook-deliveries/{delivery_id}/redeliver", {
          params: { path: { location_id: loc, delivery_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: integrationKeys.deliveriesAll(loc) }),
  });
}
