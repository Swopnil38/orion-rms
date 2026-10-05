import { describe, expect, it } from "vitest";

import type { OutboxEntry } from "@/lib/offline/outbox";

import { printState } from "./print-state";

const entry = (over: Partial<OutboxEntry> = {}): OutboxEntry => ({
  id: "e1",
  key: "k1",
  method: "POST",
  url: "/print",
  label: "Print",
  createdAt: 0,
  attempts: 0,
  status: "pending",
  ...over,
});

describe("printState (POS-07)", () => {
  it("is idle with nothing queued", () => {
    expect(printState([], true, false)).toEqual({ kind: "idle" });
  });
  it("is sending while a request waits and the device is online", () => {
    expect(printState([entry()], true, false)).toEqual({ kind: "sending" });
  });
  it("is offline-queued while a request waits without a connection", () => {
    expect(printState([entry()], false, false)).toEqual({ kind: "offline" });
  });
  it("is sent once the request reached the server", () => {
    expect(printState([], true, true)).toEqual({ kind: "sent" });
  });
  it("shows a refused request with the server's message, even offline", () => {
    const failed = entry({
      status: "failed",
      error: { status: 422, code: "no_printer", message: "No printer set up" },
    });
    expect(printState([failed], false, true)).toEqual({ kind: "error", entryId: "e1", message: "No printer set up" });
  });
});
