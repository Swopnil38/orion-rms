import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/client";

const sendJson = vi.fn();
vi.mock("@/lib/api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/client")>();
  return { ...actual, sendJson: (...args: unknown[]) => sendJson(...args) };
});

async function fresh() {
  vi.resetModules();
  return import("./outbox");
}

describe("outbox", () => {
  beforeEach(() => {
    localStorage.clear();
    sendJson.mockReset();
    vi.useFakeTimers();
  });
  afterEach(() => vi.useRealTimers());

  it("sends entries in order with a stable idempotency key and clears them", async () => {
    const o = await fresh();
    const calls: string[] = [];
    sendJson.mockImplementation(async (_m: string, url: string) => {
      calls.push(url);
      return {};
    });
    o.enqueue({ method: "POST", url: "/a", label: "a" });
    o.enqueue({ method: "POST", url: "/b", label: "b" });
    await o.flush();
    expect(calls).toEqual(["/a", "/b"]);
    expect(o.useOutboxStore.getState().entries).toEqual([]);
  });

  it("retries network failures with the same key and never reorders", async () => {
    const o = await fresh();
    sendJson.mockRejectedValueOnce(new TypeError("offline")).mockResolvedValue({});
    const first = o.enqueue({ method: "POST", url: "/a", label: "a" });
    o.enqueue({ method: "POST", url: "/b", label: "b" });
    await o.flush();
    expect(o.useOutboxStore.getState().entries.map((e) => e.url)).toEqual(["/a", "/b"]);
    await vi.advanceTimersByTimeAsync(2_000);
    await o.flush();
    const keys = sendJson.mock.calls.filter((c) => c[1] === "/a").map((c) => c[3]);
    expect(keys).toEqual([first.key, first.key]);
    expect(o.useOutboxStore.getState().entries).toEqual([]);
  });

  it("stops at a rejected write and keeps later writes queued", async () => {
    const o = await fresh();
    sendJson.mockRejectedValueOnce(new ApiError(422, { code: "item_86d", message: "86'd" }));
    const bad = o.enqueue({ method: "POST", url: "/a", label: "a" });
    o.enqueue({ method: "POST", url: "/b", label: "b" });
    await o.flush();
    const [a, b] = o.useOutboxStore.getState().entries;
    expect(a?.status).toBe("failed");
    expect(a?.error?.code).toBe("item_86d");
    expect(b?.status).toBe("pending");
    expect(sendJson).toHaveBeenCalledTimes(1);
    sendJson.mockResolvedValue({});
    o.discard(bad.id);
    await o.flush();
    expect(o.useOutboxStore.getState().entries).toEqual([]);
  });

  it("survives a reload", async () => {
    let o = await fresh();
    sendJson.mockRejectedValue(new TypeError("offline"));
    o.enqueue({ method: "POST", url: "/a", label: "a", body: { x: 1 } });
    await o.flush();
    o = await fresh();
    expect(o.useOutboxStore.getState().entries[0]?.body).toEqual({ x: 1 });
  });
});

describe("isRetryable", () => {
  it("retries a request that is still in progress under the same idempotency key", async () => {
    const { isRetryable } = await fresh();
    expect(isRetryable(new ApiError(409, { code: "request_in_progress", message: "busy" }))).toBe(true);
    expect(isRetryable(new ApiError(409, { code: "conflict", message: "no" }))).toBe(false);
  });
});
