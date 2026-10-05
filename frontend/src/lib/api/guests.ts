"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";

/** Guest records (GST-01) and personal-data requests (GST-06). */

export type Guest = Schemas["Guest"];
export type GuestDetail = Schemas["GuestDetail"];
export type GuestVisit = Schemas["GuestVisit"];
export type GuestWrite = Schemas["GuestWriteRequest"];
export type GuestExport = Schemas["GuestExport"];

export const guestKeys = {
  all: (locationId: string) => ["locations", locationId, "guests"] as const,
  search: (locationId: string, q: string) => ["locations", locationId, "guests", "search", q] as const,
  detail: (locationId: string, guestId: string) => ["locations", locationId, "guests", "detail", guestId] as const,
};

/** Search by name, phone or email; an empty query lists recent guests. */
export function useGuestSearch(locationId: string, q: string, enabled = true) {
  const query = q.trim();
  return useQuery({
    queryKey: guestKeys.search(locationId, query),
    enabled,
    placeholderData: keepPreviousData,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/guests", {
          params: { path: { location_id: locationId }, query: query ? { q: query } : {} },
        }),
      ),
  });
}

export function useGuest(locationId: string, guestId: string | null | undefined) {
  return useQuery({
    queryKey: guestKeys.detail(locationId, guestId ?? ""),
    enabled: Boolean(guestId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/guests/{guest_id}", {
          params: { path: { location_id: locationId, guest_id: guestId ?? "" } },
        }),
      ),
  });
}

export function useCreateGuest(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: GuestWrite) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/guests", {
          params: { path: { location_id: locationId } },
          body,
        }),
      ),
    onSuccess: (guest) => {
      queryClient.setQueryData(guestKeys.detail(locationId, guest.id), guest);
      void queryClient.invalidateQueries({ queryKey: [...guestKeys.all(locationId), "search"] });
    },
  });
}

export function useUpdateGuest(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: GuestWrite }) =>
      unwrap(
        await api.PATCH("/api/v1/locations/{location_id}/guests/{guest_id}", {
          params: { path: { location_id: locationId, guest_id: id } },
          body,
        }),
      ),
    onSuccess: (guest) => {
      queryClient.setQueryData(guestKeys.detail(locationId, guest.id), guest);
      void queryClient.invalidateQueries({ queryKey: [...guestKeys.all(locationId), "search"] });
    },
  });
}

/** GST-06: everything held about a guest, as JSON (the server audits the export). */
export function useExportGuest(locationId: string) {
  return useMutation({
    mutationFn: async (guestId: string) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/guests/{guest_id}/export", {
          params: { path: { location_id: locationId, guest_id: guestId } },
        }),
      ),
  });
}

/** GST-06: anonymize a guest; financial records stay without the name. */
export function useAnonymizeGuest(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string }) => {
      const result = await api.POST("/api/v1/locations/{location_id}/guests/{guest_id}/anonymize", {
        params: { path: { location_id: locationId, guest_id: id } },
        body: { reason },
      });
      if (!result.response.ok) unwrap(result);
    },
    onSuccess: (_data, { id }) => {
      queryClient.removeQueries({ queryKey: guestKeys.detail(locationId, id) });
      void queryClient.invalidateQueries({ queryKey: guestKeys.all(locationId) });
    },
  });
}

/** Triggers a browser download of a JSON document. */
export function downloadJson(filename: string, data: unknown): void {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
