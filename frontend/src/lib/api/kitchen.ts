"use client";

import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef } from "react";

import { applyKitchenOps, mergeTicket, parseKitchenOp, type KitchenOp, type Ticket } from "@/lib/kds/board-model";
import { enqueue, onSynced, useOutbox, type OutboxEntry } from "@/lib/offline/outbox";
import { useRealtime } from "@/lib/realtime/use-realtime";

import { api, unwrap, type Schemas } from "./client";

/** Kitchen Display data (KDS-01..05): stations, the live board, and queued kitchen writes. */

export type Station = Schemas["Station"];
export type Board = Schemas["Board"] & {
  /** server clock − device clock when the board was read, so ages use kitchen-wide time. */
  clockOffsetMs: number;
};

export const kitchenKeys = {
  all: (locationId: string) => ["locations", locationId, "kitchen"] as const,
  stations: (locationId: string) => ["locations", locationId, "kitchen", "stations"] as const,
  boards: (locationId: string) => ["locations", locationId, "kitchen", "board"] as const,
  board: (locationId: string, stationId: string) => ["locations", locationId, "kitchen", "board", stationId] as const,
  counterOrders: (locationId: string) => ["locations", locationId, "kitchen", "counter-orders"] as const,
};

/** Outbox group for this location's kitchen writes. */
export const kitchenGroup = (locationId: string) => `kds:${locationId}`;

const BASE = (locationId: string) => `/api/v1/locations/${locationId}/kitchen`;

/** Fallback poll while the realtime socket is down, so the line never goes blind. */
const POLL_WHEN_DISCONNECTED_MS = 5_000;

export function useStations(locationId: string) {
  return useQuery({
    queryKey: kitchenKeys.stations(locationId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/kitchen/stations", {
          params: { path: { location_id: locationId } },
        }),
      ),
    staleTime: 5 * 60_000,
  });
}

async function fetchBoard(locationId: string, stationId: string): Promise<Board> {
  const board = unwrap(
    await api.GET("/api/v1/locations/{location_id}/kitchen/stations/{station_id}/board", {
      params: { path: { location_id: locationId, station_id: stationId } },
    }),
  );
  return { ...board, clockOffsetMs: Date.parse(board.server_time) - Date.now() };
}

/** Kitchen writes waiting in the outbox for this location, as board operations. */
export function usePendingKitchenOps(locationId: string): { ops: KitchenOp[]; recalling: boolean } {
  const { entries } = useOutbox(kitchenGroup(locationId));
  return useMemo(() => {
    const ops = entries.map((e) => parseKitchenOp(e.url)).filter((op): op is KitchenOp => op !== null);
    return { ops, recalling: ops.some((op) => op.kind === "recall") };
  }, [entries]);
}

/**
 * The live board for one station (KDS-02): server tickets, kept fresh by the ``kitchen``
 * realtime topic (refetched on reconnect, polled while disconnected), with queued writes
 * applied on top so a bump shows at once even offline.
 */
export function useBoard(
  locationId: string,
  station: Station | undefined,
  /** Called with tickets that appear after the first load (for screen-reader announcements). */
  onNewTickets?: (tickets: Ticket[]) => void,
) {
  const queryClient = useQueryClient();
  const onNew = useRef(onNewTickets);
  useEffect(() => {
    onNew.current = onNewTickets;
  });
  const stationId = station?.id ?? "";
  const isExpo = station?.is_expo ?? false;
  const key = kitchenKeys.board(locationId, stationId);

  const connected = useRealtime(
    locationId,
    "kitchen",
    (event) => {
      if (!stationId) return;
      // Expo shows "ready" marks from every station, so any kitchen change matters to it.
      if (isExpo || event.data.station_id === stationId) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
    },
    () => void queryClient.invalidateQueries({ queryKey: kitchenKeys.all(locationId) }),
  );

  const query = useQuery({
    queryKey: key,
    queryFn: async () => {
      const previous = queryClient.getQueryData<Board>(key);
      const next = await fetchBoard(locationId, stationId);
      if (previous) {
        const known = new Set(previous.tickets.map((t) => t.id));
        const fresh = next.tickets.filter((t) => !known.has(t.id));
        if (fresh.length) onNew.current?.(fresh);
      }
      return next;
    },
    enabled: Boolean(stationId),
    refetchInterval: connected ? false : POLL_WHEN_DISCONNECTED_MS,
    refetchOnWindowFocus: true,
  });

  const { ops, recalling } = usePendingKitchenOps(locationId);
  const tickets = useMemo(() => (query.data ? applyKitchenOps(query.data.tickets, ops) : []), [query.data, ops]);

  return { ...query, tickets, recalling, connected };
}

function isTicketBody(value: unknown): value is Ticket {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as Ticket).id === "string" &&
    typeof (value as Ticket).station_id === "string" &&
    Array.isArray((value as Ticket).items)
  );
}

/** Put a synced ticket body into every cached board of its station. */
export function patchBoards(queryClient: QueryClient, locationId: string, ticket: Ticket) {
  queryClient.setQueriesData<Board>({ queryKey: kitchenKeys.boards(locationId) }, (board) =>
    board && board.station.id === ticket.station_id ? { ...board, tickets: mergeTicket(board.tickets, ticket) } : board,
  );
}

/**
 * When a queued kitchen write is accepted, show the server's ticket at once (no flicker
 * between the outbox entry clearing and the refetch), then refetch the boards.
 */
export function useKitchenSync(locationId: string) {
  const queryClient = useQueryClient();
  useEffect(
    () =>
      onSynced((entry: OutboxEntry, result: unknown) => {
        if (entry.group !== kitchenGroup(locationId)) return;
        if (isTicketBody(result)) patchBoards(queryClient, locationId, result);
        void queryClient.invalidateQueries({ queryKey: kitchenKeys.boards(locationId) });
        void queryClient.invalidateQueries({ queryKey: kitchenKeys.counterOrders(locationId) });
      }),
    [queryClient, locationId],
  );
}

function queue(locationId: string, path: string, label: string): OutboxEntry {
  return enqueue({ method: "POST", url: `${BASE(locationId)}${path}`, label, group: kitchenGroup(locationId) });
}

/** Kitchen actions. Each goes through the offline outbox (ordered, idempotent, retried). */
export const kitchenActions = {
  start: (locationId: string, ticketId: string, label: string) =>
    queue(locationId, `/tickets/${ticketId}/start`, label),
  bumpTicket: (locationId: string, ticketId: string, label: string) =>
    queue(locationId, `/tickets/${ticketId}/bump`, label),
  bumpItem: (locationId: string, itemId: string, label: string) =>
    queue(locationId, `/ticket-items/${itemId}/bump`, label),
  acknowledgeAllergy: (locationId: string, itemId: string, label: string) =>
    queue(locationId, `/ticket-items/${itemId}/acknowledge-allergy`, label),
  recall: (locationId: string, stationId: string, label: string) =>
    queue(locationId, `/stations/${stationId}/recall`, label),
  /** Expo: the customer took their counter order (J-02). */
  collect: (locationId: string, checkId: string, label: string) =>
    queue(locationId, `/counter-orders/${checkId}/collect`, label),
};
