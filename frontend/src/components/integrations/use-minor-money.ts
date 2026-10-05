"use client";

import { useMoney, useSurface } from "@/lib/surface";

/** Amounts the accounting and reconciliation APIs send are minor units in the location's currency. */
export function useMinorMoney(): (minor: number) => string {
  const { location } = useSurface();
  const money = useMoney();
  return (minor) => money({ amount: minor, currency: location.currency });
}
