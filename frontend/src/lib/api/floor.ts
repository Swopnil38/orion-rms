"use client";

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useEffect } from "react";

import { enqueue, onSynced } from "@/lib/offline/outbox";
import { useRealtime } from "@/lib/realtime/use-realtime";

import { api, unwrap, type Schemas } from "./client";

/** Floor plans, live floor, reservations and waitlist (FOH-01..04). */

export type Floor = Schemas["Floor"];
export type FloorPlan = Schemas["FloorPlan"];
export type Section = Schemas["Section"];
export type TableRow = Schemas["Table"];
export type TableState = Schemas["TableState"];
export type Seating = Schemas["Seating"];
export type Reservation = Schemas["Reservation"];
export type ReservationStatus = Schemas["ReservationStatusEnum"];
export type ReservationSettings = Schemas["ReservationSettings"];
export type ReservationWrite = Schemas["ReservationWriteRequest"];
export type ReservationUpdate = Schemas["PatchedReservationUpdateRequest"];
export type ReservationAction = Schemas["ReservationActionActionEnum"];
export type WaitlistEntry = Schemas["WaitlistEntry"];
export type WaitlistWrite = Schemas["WaitlistWriteRequest"];
export type WaitlistAction = Schemas["WaitlistActionActionEnum"];
export type TableShape = Schemas["ShapeEnum"];
export type TableZone = Schemas["ZoneEnum"];
export type TableWrite = Schemas["TableRequest"];

/** Table states the floor endpoint reports (FOH-02). */
export const TABLE_STATES = [
  "available",
  "reserved",
  "seated",
  "ordered",
  "mains_out",
  "check_dropped",
  "paid",
  "needs_cleaning",
] as const;
export type TableStateKey = (typeof TABLE_STATES)[number];

export function tableStateKey(raw: string): TableStateKey {
  return (TABLE_STATES as readonly string[]).includes(raw) ? (raw as TableStateKey) : "available";
}

export const floorKeys = {
  all: (locationId: string) => ["locations", locationId, "floor"] as const,
  floor: (locationId: string) => ["locations", locationId, "floor", "live"] as const,
  reservations: (locationId: string) => ["locations", locationId, "floor", "reservations"] as const,
  reservationsDay: (locationId: string, day: string | undefined) =>
    ["locations", locationId, "floor", "reservations", day ?? "today"] as const,
  waitlist: (locationId: string) => ["locations", locationId, "floor", "waitlist"] as const,
  settings: (locationId: string) => ["locations", locationId, "floor", "settings"] as const,
  availability: (locationId: string, startsAt: string, partySize: number, duration?: number) =>
    ["locations", locationId, "floor", "availability", startsAt, partySize, duration ?? 0] as const,
};

const base = (locationId: string) => `/api/v1/locations/${locationId}`;
const path = (locationId: string) => ({ params: { path: { location_id: locationId } } });

// --- Queries ---------------------------------------------------------------------------------

export function useFloor(locationId: string) {
  return useQuery({
    queryKey: floorKeys.floor(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/floor", path(locationId))),
  });
}

/** Reservations for one business day (YYYY-MM-DD), or today when ``day`` is undefined. */
export function useReservations(locationId: string, day?: string) {
  return useQuery({
    queryKey: floorKeys.reservationsDay(locationId, day),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/reservations", {
          params: { path: { location_id: locationId }, query: day ? { day } : {} },
        }),
      ),
  });
}

export function useWaitlist(locationId: string) {
  return useQuery({
    queryKey: floorKeys.waitlist(locationId),
    queryFn: async () => unwrap(await api.GET("/api/v1/locations/{location_id}/waitlist", path(locationId))),
  });
}

export function useReservationSettings(locationId: string) {
  return useQuery({
    queryKey: floorKeys.settings(locationId),
    queryFn: async () =>
      unwrap(await api.GET("/api/v1/locations/{location_id}/reservations/settings", path(locationId))),
  });
}

/** Tables free for a party at a time (for holding tables on a booking). */
export function useAvailability(
  locationId: string,
  input: { startsAt: string | null; partySize: number; durationMinutes?: number },
) {
  const enabled = Boolean(input.startsAt) && input.partySize > 0;
  return useQuery({
    queryKey: floorKeys.availability(locationId, input.startsAt ?? "", input.partySize, input.durationMinutes),
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/reservations/availability", {
          params: {
            path: { location_id: locationId },
            query: {
              starts_at: input.startsAt ?? "",
              party_size: input.partySize,
              ...(input.durationMinutes ? { duration_minutes: input.durationMinutes } : {}),
            },
          },
        }),
      ).tables,
  });
}

// --- Live updates ----------------------------------------------------------------------------

function invalidateFloor(queryClient: QueryClient, locationId: string) {
  void queryClient.invalidateQueries({ queryKey: floorKeys.all(locationId) });
}

/**
 * Keeps floor, reservations and waitlist caches fresh: realtime ``host`` events, a refetch on
 * reconnect, and a refetch after each host write the outbox delivers. Returns socket status.
 */
export function useFloorLive(locationId: string): boolean {
  const queryClient = useQueryClient();
  useEffect(
    () =>
      onSynced((entry, result) => {
        if (entry.group !== HOST_GROUP) return;
        // Swap the optimistic client id for the server one before the refetch lands, so a
        // follow-up action (clear, notify) never targets an id the server does not know.
        if (entry.method === "POST" && isWithId(result)) {
          if (entry.url.endsWith("/floor/seatings")) {
            queryClient.setQueryData<Floor>(floorKeys.floor(locationId), (f) =>
              f ? replaceSeatingId(f, entry.id, result.id) : f,
            );
          } else if (entry.url.endsWith("/waitlist")) {
            queryClient.setQueryData<WaitlistEntry[]>(floorKeys.waitlist(locationId), (rows) =>
              rows?.map((e) => (e.id === entry.id ? { ...e, id: result.id } : e)),
            );
          }
        }
        invalidateFloor(queryClient, locationId);
      }),
    [queryClient, locationId],
  );
  return useRealtime(
    locationId,
    "host",
    (event) => {
      if (event.event === "floor.changed") {
        void queryClient.invalidateQueries({ queryKey: floorKeys.floor(locationId) });
      } else if (event.event === "reservations.changed") {
        void queryClient.invalidateQueries({ queryKey: floorKeys.reservations(locationId) });
        void queryClient.invalidateQueries({ queryKey: floorKeys.floor(locationId) });
      } else if (event.event === "waitlist.changed") {
        void queryClient.invalidateQueries({ queryKey: floorKeys.waitlist(locationId) });
      }
    },
    () => invalidateFloor(queryClient, locationId),
  );
}

// --- Optimistic cache updates (pure, unit tested) --------------------------------------------

function isWithId(value: unknown): value is { id: string } {
  return typeof value === "object" && value !== null && typeof (value as { id?: unknown }).id === "string";
}

/** Once the server accepts a seating, its tables carry the server seating id. */
export function replaceSeatingId(floor: Floor, clientId: string, serverId: string): Floor {
  return {
    ...floor,
    tables: floor.tables.map((row) =>
      row.seating?.id === clientId ? { ...row, seating: { ...row.seating, id: serverId } } : row,
    ),
  };
}

export interface SeatInput {
  tableIds: string[];
  covers: number;
  reservationId?: string | null;
  waitlistEntryId?: string | null;
  guestId?: string | null;
  guestName?: string;
  notes?: string;
}

/** The floor as it will look once a party is seated at ``tableIds`` (combined when several). */
export function applySeat(floor: Floor, input: SeatInput, clientId: string, now: string): Floor {
  const seating: Seating = {
    id: clientId,
    table_ids: input.tableIds,
    covers: input.covers,
    status: "seated",
    seated_at: now,
    guest_id: input.guestId ?? null,
    guest_name: input.guestName ?? "",
    reservation_id: input.reservationId ?? null,
    server_id: null,
    server_name: "",
    notes: input.notes ?? "",
  };
  return {
    ...floor,
    tables: floor.tables.map((row) =>
      row.table.id && input.tableIds.includes(row.table.id) ? { ...row, state: "seated", seating } : row,
    ),
  };
}

/** Tables of a cleared party need cleaning. */
export function applyClear(floor: Floor, seatingId: string): Floor {
  return {
    ...floor,
    tables: floor.tables.map((row) =>
      row.seating?.id === seatingId ? { ...row, state: "needs_cleaning", seating: null } : row,
    ),
  };
}

export function applyClean(floor: Floor, tableId: string): Floor {
  return {
    ...floor,
    tables: floor.tables.map((row) =>
      row.table.id === tableId && row.state === "needs_cleaning"
        ? { ...row, state: row.upcoming ? "reserved" : "available" }
        : row,
    ),
  };
}

const ACTION_STATUS: Record<ReservationAction, ReservationStatus> = {
  confirm: "confirmed",
  arrive: "arrived",
  cancel: "canceled",
  no_show: "no_show",
};

export function applyReservationStatus(
  rows: Reservation[],
  reservationId: string,
  status: ReservationStatus,
  now: string,
): Reservation[] {
  return rows.map((r) =>
    r.id === reservationId
      ? { ...r, status, arrived_at: status === "arrived" ? (r.arrived_at ?? now) : r.arrived_at }
      : r,
  );
}

export function reservationActionStatus(action: ReservationAction): ReservationStatus {
  return ACTION_STATUS[action];
}

export function applyWaitlistAdd(rows: WaitlistEntry[], input: WaitlistWrite, clientId: string, now: string) {
  const entry: WaitlistEntry = {
    id: clientId,
    guest_id: null,
    name: input.name,
    phone: input.phone ?? "",
    party_size: input.party_size,
    quoted_minutes: input.quoted_minutes,
    status: "waiting",
    notes: input.notes ?? "",
    created_at: now,
    notified_at: null,
    seated_at: null,
    actual_wait_minutes: null,
  };
  return [...rows, entry];
}

export function applyWaitlistAction(rows: WaitlistEntry[], entryId: string, action: WaitlistAction, now: string) {
  if (action === "notify") {
    return rows.map((e) => (e.id === entryId ? { ...e, status: "notified" as const, notified_at: now } : e));
  }
  return rows.filter((e) => e.id !== entryId);
}

// --- Host writes (through the offline outbox) ------------------------------------------------

/** Outbox group for every host-stand write. */
export const HOST_GROUP = "host";

/**
 * Host stand writes (FOH-02..04, J-05, J-06). Each one updates the cache at once, is queued in
 * the offline outbox with a stable idempotency key, and is reconciled by a refetch once synced.
 */
export function useHostActions(locationId: string) {
  const queryClient = useQueryClient();
  const t = useTranslations("fohOutbox");
  const now = () => new Date().toISOString();

  const patch = <T>(key: readonly unknown[], update: (value: T) => T) =>
    queryClient.setQueriesData<T>({ queryKey: key }, (value) => (value === undefined ? value : update(value)));

  return {
    seat(input: SeatInput & { tableNames: string }) {
      const entry = enqueue({
        method: "POST",
        url: `${base(locationId)}/floor/seatings`,
        body: {
          table_ids: input.tableIds,
          covers: input.covers,
          reservation_id: input.reservationId ?? null,
          waitlist_entry_id: input.waitlistEntryId ?? null,
          guest_id: input.guestId ?? null,
          notes: input.notes ?? "",
        },
        label: t("seat", { tables: input.tableNames, covers: input.covers }),
        group: HOST_GROUP,
      });
      patch<Floor>(floorKeys.floor(locationId), (f) => applySeat(f, input, entry.id, now()));
      if (input.reservationId) {
        const id = input.reservationId;
        patch<Reservation[]>(floorKeys.reservations(locationId), (rows) =>
          applyReservationStatus(rows, id, "seated", now()),
        );
      }
      if (input.waitlistEntryId) {
        const id = input.waitlistEntryId;
        patch<WaitlistEntry[]>(floorKeys.waitlist(locationId), (rows) => rows.filter((e) => e.id !== id));
      }
      return entry;
    },

    reservation(reservation: Reservation, action: ReservationAction, reason?: string) {
      const entry = enqueue({
        method: "POST",
        url: `${base(locationId)}/reservations/${reservation.id}/actions`,
        body: reason ? { action, reason } : { action },
        label: t(`reservation_${action}`, { name: reservation.guest_name }),
        group: HOST_GROUP,
      });
      patch<Reservation[]>(floorKeys.reservations(locationId), (rows) =>
        applyReservationStatus(rows, reservation.id, reservationActionStatus(action), now()),
      );
      return entry;
    },

    addToWaitlist(input: WaitlistWrite) {
      const entry = enqueue({
        method: "POST",
        url: `${base(locationId)}/waitlist`,
        body: input,
        label: t("waitlistAdd", { name: input.name, size: input.party_size }),
        group: HOST_GROUP,
      });
      patch<WaitlistEntry[]>(floorKeys.waitlist(locationId), (rows) => applyWaitlistAdd(rows, input, entry.id, now()));
      return entry;
    },

    waitlist(waitlistEntry: WaitlistEntry, action: WaitlistAction) {
      const entry = enqueue({
        method: "POST",
        url: `${base(locationId)}/waitlist/${waitlistEntry.id}/actions`,
        body: { action },
        label: t(`waitlist_${action}`, { name: waitlistEntry.name }),
        group: HOST_GROUP,
      });
      patch<WaitlistEntry[]>(floorKeys.waitlist(locationId), (rows) =>
        applyWaitlistAction(rows, waitlistEntry.id, action, now()),
      );
      return entry;
    },

    clear(seating: Seating, tableNames: string) {
      const entry = enqueue({
        method: "POST",
        url: `${base(locationId)}/floor/seatings/${seating.id}/clear`,
        label: t("clear", { tables: tableNames }),
        group: HOST_GROUP,
      });
      patch<Floor>(floorKeys.floor(locationId), (f) => applyClear(f, seating.id));
      return entry;
    },

    clean(table: TableRow) {
      const tableId = table.id ?? "";
      const entry = enqueue({
        method: "POST",
        url: `${base(locationId)}/floor/tables/${tableId}/clean`,
        label: t("clean", { table: table.name }),
        group: HOST_GROUP,
      });
      patch<Floor>(floorKeys.floor(locationId), (f) => applyClean(f, tableId));
      return entry;
    },
  };
}

// --- Online writes (bookings and the desk) ---------------------------------------------------

/** A booking needs the server's answer (capacity, double-booking), so it is not queued offline. */
export function useCreateReservation(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: ReservationWrite) =>
      unwrap(await api.POST("/api/v1/locations/{location_id}/reservations", { ...path(locationId), body })),
    onSuccess: () => invalidateFloor(queryClient, locationId),
  });
}

export function useUpdateReservation(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: ReservationUpdate }) =>
      unwrap(
        await api.PATCH("/api/v1/locations/{location_id}/reservations/{reservation_id}", {
          params: { path: { location_id: locationId, reservation_id: id } },
          body,
        }),
      ),
    onSuccess: () => invalidateFloor(queryClient, locationId),
  });
}

export function useReservationAction(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, action, reason }: { id: string; action: ReservationAction; reason?: string }) =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/reservations/{reservation_id}/actions", {
          params: { path: { location_id: locationId, reservation_id: id } },
          body: reason ? { action, reason } : { action },
        }),
      ),
    onSuccess: () => invalidateFloor(queryClient, locationId),
  });
}

export function useUpdateReservationSettings(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: ReservationSettings) =>
      unwrap(await api.PUT("/api/v1/locations/{location_id}/reservations/settings", { ...path(locationId), body })),
    onSuccess: (data) => queryClient.setQueryData(floorKeys.settings(locationId), data),
  });
}

export function useSaveFloorPlan(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, name, sortOrder }: { id?: string; name: string; sortOrder: number }) => {
      const body = { name, sort_order: sortOrder };
      return id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/floor/plans/{plan_id}", {
              params: { path: { location_id: locationId, plan_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/floor/plans", { ...path(locationId), body }));
    },
    onSuccess: () => invalidateFloor(queryClient, locationId),
  });
}

export function useArchiveFloorPlan(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (planId: string) => {
      const result = await api.DELETE("/api/v1/locations/{location_id}/floor/plans/{plan_id}", {
        params: { path: { location_id: locationId, plan_id: planId } },
      });
      if (!result.response.ok) unwrap(result);
    },
    onSuccess: () => invalidateFloor(queryClient, locationId),
  });
}

export function useSaveLayout(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ planId, tables }: { planId: string; tables: TableWrite[] }) =>
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/floor/plans/{plan_id}/layout", {
          params: { path: { location_id: locationId, plan_id: planId } },
          body: { tables },
        }),
      ),
    onSuccess: (floor) => queryClient.setQueryData(floorKeys.floor(locationId), floor),
  });
}

export function useSaveSection(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, name, colorIndex }: { id?: string; name: string; colorIndex: number }) => {
      const body = { name, color_index: colorIndex };
      return id
        ? unwrap(
            await api.PUT("/api/v1/locations/{location_id}/floor/sections/{section_id}", {
              params: { path: { location_id: locationId, section_id: id } },
              body,
            }),
          )
        : unwrap(await api.POST("/api/v1/locations/{location_id}/floor/sections", { ...path(locationId), body }));
    },
    onSuccess: () => invalidateFloor(queryClient, locationId),
  });
}

export function useArchiveSection(locationId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (sectionId: string) => {
      const result = await api.DELETE("/api/v1/locations/{location_id}/floor/sections/{section_id}", {
        params: { path: { location_id: locationId, section_id: sectionId } },
      });
      if (!result.response.ok) unwrap(result);
    },
    onSuccess: () => invalidateFloor(queryClient, locationId),
  });
}
