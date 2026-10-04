"use client";

import { createContext, useContext, useMemo, type ReactNode } from "react";

import type { Schemas } from "@/lib/api/client";
import { formatMoney, type Money } from "@/lib/format";

export type Location = Schemas["Location"];

export interface SurfaceContextValue {
  location: Location;
  /** Permissions at this location for whoever is using the screen (user or device-only KDS). */
  permissions: readonly string[];
  /** Signed-in user, or null for a device-only session (KDS). */
  user: { id: string; name: string } | null;
}

const SurfaceContext = createContext<SurfaceContextValue | null>(null);

/** Location, permissions and user for every screen under a surface (POS, KDS, Host, Desk, Staff). */
export function SurfaceProvider({ value, children }: { value: SurfaceContextValue; children: ReactNode }) {
  return <SurfaceContext.Provider value={value}>{children}</SurfaceContext.Provider>;
}

export function useSurface(): SurfaceContextValue {
  const value = useContext(SurfaceContext);
  if (!value) throw new Error("useSurface must be used inside a SurfaceProvider");
  return value;
}

export function useCan(permission: string): boolean {
  return useSurface().permissions.includes(permission);
}

/** Formats money with the location's locale (Design System §6). */
export function useMoney(): (value: Money | null | undefined) => string {
  const { location } = useSurface();
  return useMemo(
    () => (value: Money | null | undefined) => (value ? formatMoney(value, location.locale || "en-US") : "—"),
    [location.locale],
  );
}

/** Builds a Money in the location's currency from minor units. */
export function useMinor(): (amount: number) => Money {
  const { location } = useSurface();
  return (amount: number) => ({ amount, currency: location.currency });
}
