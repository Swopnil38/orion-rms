"use client";

import { useSyncExternalStore } from "react";

const MINUTE = 60_000;

function subscribe(callback: () => void) {
  const id = window.setInterval(callback, 5_000);
  return () => window.clearInterval(id);
}

const getMinute = () => Math.floor(Date.now() / MINUTE);

/** The current time to the minute (for status-strip clocks); null during server render. */
export function useClock(): Date | null {
  const minute = useSyncExternalStore(subscribe, getMinute, () => null);
  return minute === null ? null : new Date(minute * MINUTE);
}
