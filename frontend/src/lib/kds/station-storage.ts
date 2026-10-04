/** The station a KDS screen shows, remembered per device and location (KDS-01). Storage can be
 * unavailable (private mode, blocked): then the cook simply picks again. */

const key = (locationId: string) => `orion.kds.station.${locationId}`;

export function readStation(locationId: string): string | null {
  try {
    return globalThis.localStorage?.getItem(key(locationId)) ?? null;
  } catch {
    return null;
  }
}

export function storeStation(locationId: string, stationId: string | null): void {
  try {
    if (stationId) globalThis.localStorage?.setItem(key(locationId), stationId);
    else globalThis.localStorage?.removeItem(key(locationId));
  } catch {
    // Not remembered on this device; the screen still works for this session.
  }
}
