"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { useRealtime } from "@/lib/realtime/use-realtime";

import { api, unwrap, type Schemas } from "./client";

/** Customer-facing display (POS-11): the feed a paired screen shows, and the POS "show this check". */

export type CustomerDisplayState = Schemas["Display"];

export const displayKeys = {
  current: (locationId: string) => ["locations", locationId, "display"] as const,
};

const POLL_WHEN_DISCONNECTED_MS = 3_000;
/** Refetch a moment after the thank-you expires so the screen returns to its welcome. */
const THANKS_GRACE_MS = 300;

/** Milliseconds until the thank-you ends by the server clock, or null when it is not showing. */
export function thanksRemainingMs(
  display: CustomerDisplayState,
  deviceNowMs: number,
  fetchedAtMs: number,
): number | null {
  if (display.state !== "thanks" || !display.thanks_until) return null;
  const offset = Date.parse(display.server_time) - fetchedAtMs;
  return Math.max(0, Date.parse(display.thanks_until) - (deviceNowMs + offset));
}

/**
 * The live display feed: refetched when the ``display`` realtime event arrives and on reconnect,
 * polled while the socket is down, and refetched when the thank-you runs out.
 */
export function useDisplay(locationId: string) {
  const queryClient = useQueryClient();
  const key = displayKeys.current(locationId);
  const refetch = () => void queryClient.invalidateQueries({ queryKey: key });
  const connected = useRealtime(locationId, "display", refetch, refetch);

  const query = useQuery({
    queryKey: key,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/display", {
          params: { path: { location_id: locationId } },
        }),
      ),
    refetchInterval: connected ? false : POLL_WHEN_DISCONNECTED_MS,
    refetchOnWindowFocus: true,
  });

  const { data, dataUpdatedAt } = query;
  useEffect(() => {
    if (!data) return;
    const remaining = thanksRemainingMs(data, Date.now(), dataUpdatedAt);
    if (remaining === null) return;
    const id = window.setTimeout(
      () => void queryClient.invalidateQueries({ queryKey: key }),
      remaining + THANKS_GRACE_MS,
    );
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- key is derived from locationId
  }, [data, dataUpdatedAt, queryClient, locationId]);

  return { ...query, connected };
}

let presenting: Promise<void> = Promise.resolve();

/**
 * The POS shows (or, with null, clears) a check on the customer display. Best effort: the display
 * is never on the money path, so a failure is swallowed rather than interrupting the cashier.
 * Calls are sent one after another so the last one wins even if the network reorders them.
 */
export function presentCheck(locationId: string, checkId: string | null): Promise<void> {
  presenting = presenting.then(async () => {
    try {
      unwrap(
        await api.PUT("/api/v1/locations/{location_id}/display", {
          params: { path: { location_id: locationId } },
          body: { check_id: checkId },
        }),
      );
    } catch {
      // The display only mirrors the POS; the sale does not depend on it.
    }
  });
  return presenting;
}

/**
 * While a counter order is open on the POS, show it on the customer display; clear it on leaving.
 * Only a check the server already has can be shown (an order still queued offline is not).
 */
export function usePresentOnDisplay(
  locationId: string,
  check: { id: string; mode: string } | undefined,
  enabled: boolean,
) {
  const checkId = check?.mode === "counter" ? check.id : null;
  useEffect(() => {
    if (!enabled || !checkId) return;
    void presentCheck(locationId, checkId);
    return () => void presentCheck(locationId, null);
  }, [locationId, checkId, enabled]);
}
