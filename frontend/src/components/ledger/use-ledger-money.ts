"use client";

import { useMemo } from "react";

import { formatMoney, minorUnitDigits } from "@/lib/format";
import { useSurface } from "@/lib/surface";

/**
 * Ledger amounts are integer minor units in the location's currency. ``full`` is for tables and
 * tooltips; ``axis`` is the compact figure for a chart axis. Both go through Intl, never a float sum.
 */
export function useLedgerMoney() {
  const { location } = useSurface();
  const locale = location.locale || "en-US";
  const currency = location.currency;
  return useMemo(() => {
    const digits = minorUnitDigits(currency);
    const compact = new Intl.NumberFormat(locale, {
      style: "currency",
      currency,
      notation: "compact",
      maximumFractionDigits: 0,
    });
    return {
      currency,
      full: (amount: number) => formatMoney({ amount, currency }, locale),
      axis: (amount: number) => compact.format(amount / 10 ** digits),
    };
  }, [locale, currency]);
}
