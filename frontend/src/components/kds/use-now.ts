"use client";

import { useEffect, useState } from "react";

/** The device time, re-read every ``intervalMs`` (ticket timers re-colour locally each second). */
export function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
  return now;
}
