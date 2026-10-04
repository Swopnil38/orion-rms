"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";

import { realtime, type RealtimeEvent } from "./socket";

function subscribeStatus(callback: () => void) {
  return realtime().onStatus(callback);
}

/** Whether the realtime socket is connected. */
export function useRealtimeConnected(): boolean {
  return useSyncExternalStore(
    subscribeStatus,
    () => realtime().connected,
    () => false,
  );
}

/**
 * Subscribe to a location topic ("pos", "kitchen", "host"). ``onEvent`` runs for each event;
 * ``onReconnect`` runs when the socket comes back so callers can refetch what they missed.
 */
export function useRealtime(
  locationId: string | undefined,
  topic: string,
  onEvent: (event: RealtimeEvent) => void,
  onReconnect?: () => void,
): boolean {
  const handler = useRef(onEvent);
  const reconnect = useRef(onReconnect);

  useEffect(() => {
    handler.current = onEvent;
    reconnect.current = onReconnect;
  });

  useEffect(() => {
    if (!locationId) return;
    const client = realtime();
    let wasConnected = client.connected;
    const offStatus = client.onStatus((value) => {
      if (value && !wasConnected) reconnect.current?.();
      wasConnected = value;
    });
    const off = client.subscribe(locationId, topic, (event) => handler.current(event));
    return () => {
      off();
      offStatus();
    };
  }, [locationId, topic]);

  return useRealtimeConnected();
}
