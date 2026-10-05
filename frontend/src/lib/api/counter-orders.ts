"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef } from "react";

import { newlyReady, pendingCollected, visibleOrders, type CounterOrder } from "@/lib/kds/counter-orders";
import { useOutbox } from "@/lib/offline/outbox";
import { useRealtime } from "@/lib/realtime/use-realtime";

import { api, unwrap } from "./client";
import { kitchenGroup, kitchenKeys } from "./kitchen";

const POLL_WHEN_DISCONNECTED_MS = 5_000;

/**
 * Counter orders for the expo screen: kept fresh by the ``kitchen`` realtime topic, polled while
 * the socket is down, with queued "collected" taps applied so the order leaves at once.
 */
export function useCounterOrders(
  locationId: string,
  /** Called with orders that turned ready after the first load (screen-reader announcement). */
  onReady?: (orders: CounterOrder[]) => void,
) {
  const queryClient = useQueryClient();
  const key = kitchenKeys.counterOrders(locationId);
  const invalidate = () => void queryClient.invalidateQueries({ queryKey: key });
  const connected = useRealtime(locationId, "kitchen", invalidate, invalidate);

  const query = useQuery({
    queryKey: key,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/kitchen/counter-orders", {
          params: { path: { location_id: locationId } },
        }),
      ),
    refetchInterval: connected ? false : POLL_WHEN_DISCONNECTED_MS,
    refetchOnWindowFocus: true,
  });

  const { entries } = useOutbox(kitchenGroup(locationId));
  const collected = useMemo(() => pendingCollected(entries), [entries]);
  const lists = useMemo(() => visibleOrders(query.data, collected), [query.data, collected]);

  const known = useRef<Set<string> | null>(null);
  const announce = useRef(onReady);
  useEffect(() => {
    announce.current = onReady;
  });
  useEffect(() => {
    if (!query.data) return;
    const fresh = newlyReady(known.current, lists.ready);
    known.current = new Set(lists.ready.map((o) => o.check_id));
    if (fresh.length) announce.current?.(fresh);
  }, [query.data, lists.ready]);

  return {
    ...lists,
    isPending: query.isPending,
    isError: query.isError && !query.data,
    isFetching: query.isFetching,
    refetch: query.refetch,
    clockOffsetMs: query.data ? Date.parse(query.data.server_time) - query.dataUpdatedAt : 0,
  };
}
