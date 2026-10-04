"use client";

import { useInfiniteQuery } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "./client";

export type AuditEntry = Schemas["AuditEntry"];
export interface AuditFilters {
  action?: string;
  actor_id?: number;
  object_type?: string;
  object_id?: string;
  since?: string;
  until?: string;
}

export const auditKeys = {
  log: (loc: string, filters: AuditFilters) => ["locations", loc, "audit", filters] as const,
};

/** The ``cursor`` query value from a DRF next/previous link, or null. */
export function cursorFrom(link: string | null | undefined): string | null {
  if (!link) return null;
  try {
    return new URL(link, "http://localhost").searchParams.get("cursor");
  } catch {
    return null;
  }
}

/** Paged, filterable audit log (PLT-05), newest first. Read-only by design. */
export function useAuditLog(loc: string, filters: AuditFilters) {
  return useInfiniteQuery({
    queryKey: auditKeys.log(loc, filters),
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam }) =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/audit", {
          params: {
            path: { location_id: loc },
            query: { ...filters, ...(pageParam ? { cursor: pageParam } : {}) },
          },
        }),
      ),
    getNextPageParam: (page) => cursorFrom(page.next),
  });
}
