import { describe, expect, it } from "vitest";

import type { OutboxEntry } from "@/lib/offline/outbox";
import { readStation, storeStation } from "@/lib/kds/station-storage";

import { parseQuantity, pendingPrepState } from "./kds-prep";

function entry(url: string, body: unknown, method: OutboxEntry["method"] = "POST"): OutboxEntry {
  return { id: url, key: "k", method, url, body, label: "", createdAt: 0, attempts: 0, status: "pending" };
}

describe("KDS-06 queued prep, waste and 86", () => {
  it("reads queued check-offs, 86 changes and waste entries; the last write wins", () => {
    const base = "/api/v1/locations/loc";
    const state = pendingPrepState([
      entry(`${base}/inventory/prep-tasks/p1`, { done: true }, "PATCH"),
      entry(`${base}/inventory/prep-tasks/p1`, { done: false }, "PATCH"),
      entry(`${base}/menu/items/m1/eighty-six`, { is_86d: true }, "PUT"),
      entry(`${base}/inventory/waste`, { item_id: "m1", quantity: "2", reason: "dropped" }),
    ]);
    expect(state.prepDone.get("p1")).toBe(false);
    expect(state.eightySix.get("m1")).toBe(true);
    expect(state.waste).toHaveLength(1);
    expect(state.waste[0]!.body.reason).toBe("dropped");
  });

  it("validates waste quantities", () => {
    expect(parseQuantity("2")).toBe("2");
    expect(parseQuantity(" 1,5 ")).toBe("1.5");
    expect(parseQuantity("0.0001")).toBe("0.0001");
    expect(parseQuantity("0")).toBeNull();
    expect(parseQuantity("-1")).toBeNull();
    expect(parseQuantity("1.23456")).toBeNull();
    expect(parseQuantity("abc")).toBeNull();
    expect(parseQuantity("")).toBeNull();
  });
});

describe("KDS-01 station memory", () => {
  it("remembers the station per location", () => {
    storeStation("loc-a", "grill");
    expect(readStation("loc-a")).toBe("grill");
    expect(readStation("loc-b")).toBeNull();
    storeStation("loc-a", null);
    expect(readStation("loc-a")).toBeNull();
  });

  it("survives storage that throws", () => {
    const original = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      get() {
        throw new Error("blocked");
      },
    });
    try {
      expect(readStation("loc")).toBeNull();
      expect(() => storeStation("loc", "grill")).not.toThrow();
    } finally {
      if (original) Object.defineProperty(globalThis, "localStorage", original);
    }
  });
});
