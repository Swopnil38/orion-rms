import { describe, expect, it } from "vitest";

import { cursorFrom } from "@/lib/api/audit";

import { diffEntries, displayValue } from "./diff";

describe("diffEntries (PLT-05 before/after)", () => {
  it("lists changed fields first, then added, removed and unchanged", () => {
    const rows = diffEntries(
      { clock_in: "2026-10-06T20:00:00Z", role: "server", old: 1 },
      { clock_in: "2026-10-06T19:45:00Z", role: "server", reason: "Forgot to clock in" },
    );
    expect(rows).toEqual([
      { key: "clock_in", before: "2026-10-06T20:00:00Z", after: "2026-10-06T19:45:00Z", kind: "changed" },
      { key: "reason", before: "", after: "Forgot to clock in", kind: "added" },
      { key: "old", before: "1", after: "", kind: "removed" },
      { key: "role", before: "server", after: "server", kind: "same" },
    ]);
  });

  it("handles creation (no before) and deletion (no after)", () => {
    expect(diffEntries(null, { amount: 500 })).toEqual([{ key: "amount", before: "", after: "500", kind: "added" }]);
    expect(diffEntries({ amount: 500 }, null)).toEqual([{ key: "amount", before: "500", after: "", kind: "removed" }]);
    expect(diffEntries(null, null)).toEqual([]);
  });

  it("shows non-object values as a single row and nested values as JSON", () => {
    expect(diffEntries("open", "closed")).toEqual([{ key: "value", before: "open", after: "closed", kind: "changed" }]);
    expect(displayValue({ a: [1, 2] })).toBe('{"a":[1,2]}');
    expect(displayValue(null)).toBe("null");
  });
});

describe("cursorFrom", () => {
  it("reads the cursor from a DRF next link", () => {
    expect(cursorFrom("http://api.example/api/v1/locations/x/audit?cursor=cD0yMDI2&action=staff.")).toBe("cD0yMDI2");
    expect(cursorFrom(null)).toBeNull();
    expect(cursorFrom("http://api.example/api/v1/locations/x/audit")).toBeNull();
  });
});
