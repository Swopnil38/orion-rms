"use client";

import { useMemo } from "react";

import { currencySymbol } from "@/components/ui/money-input";
import { ApiError } from "@/lib/api/client";
import { useSurface } from "@/lib/surface";

/** First server validation message for a field (server errors map onto fields, §4.2). */
export function fieldError(error: unknown, field: string): string | undefined {
  if (!(error instanceof ApiError)) return undefined;
  return error.fields[field]?.[0];
}

/** Currency, locale and symbol of the current location for money inputs and decimals. */
export function useLocationMoney() {
  const { location } = useSurface();
  const locale = location.locale || "en-US";
  return useMemo(
    () => ({ currency: location.currency, locale, symbol: currencySymbol(location.currency, locale) }),
    [location.currency, locale],
  );
}

/** A short client key for list rows that have no server id yet. */
let rowSeq = 0;
export function rowKey(): string {
  rowSeq += 1;
  return `row-${rowSeq}`;
}
