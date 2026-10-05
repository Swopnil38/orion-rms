import { createEpsonDriver } from "./epson";
import { createStarDriver } from "./star";
import type { PrintDriver, PrintDriverId } from "./types";

type Registry = Partial<Record<PrintDriverId, PrintDriver>>;

let overrides: Registry = {};

/** Tests (and a demo mode) swap in fake drivers here so nothing opens a connection. */
export function setDriverOverrides(next: Registry): void {
  overrides = next;
}

/**
 * The browser driver for a printer's configured `driver`, or `null` when the browser should not
 * print it ("bridge", or a value this build does not know, such as a newer server's).
 */
export function selectDriver(id: string): PrintDriver | null {
  const override = overrides[id as PrintDriverId];
  if (override) return override;
  if (id === "epson_epos") return createEpsonDriver();
  if (id === "star_webprnt") return createStarDriver();
  return null;
}
