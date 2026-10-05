import { renderHook } from "@testing-library/react";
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

  it("retry during a run that is still failing is sent by the same flush, not left for a reload", async () => {
    const o = await fresh();
    // /a is rejected for good; /b is slow, and the person taps Retry on /a while /b is in flight.
    let releaseB: () => void = () => {};
    const calls: string[] = [];
    sendJson.mockImplementation(async (_m: string, url: string) => {
      calls.push(url);
      if (url === "/b") await new Promise<void>((resolve) => (releaseB = resolve));
      if (url === "/a" && calls.filter((c) => c === "/a").length === 1)
        throw new ApiError(422, { code: "item_86d", message: "86'd" });
      return {};
    });
    const bad = o.enqueue({ method: "POST", url: "/a", label: "a" });
    await o.flush();
    expect(o.useOutboxStore.getState().entries[0]?.status).toBe("failed");
    o.enqueue({ method: "POST", url: "/b", label: "b" }); // behind the failed head: waits
    expect(calls).toEqual(["/a"]);

    // A run starts (retry), reaches /b, and while /b is in flight the person retries /a again.
    o.retry(bad.id);
    await vi.advanceTimersByTimeAsync(0);
    expect(calls).toEqual(["/a", "/a", "/b"]);
    o.enqueue({ method: "POST", url: "/c", label: "c" });
    releaseB();
    await o.flush();
    expect(calls).toEqual(["/a", "/a", "/b", "/c"]);
    expect(o.useOutboxStore.getState().entries).toEqual([]);
  });

  it("a refused independent entry (a print job) does not hold back the writes behind it", async () => {
    const o = await fresh();
    sendJson.mockImplementation(async (_m: string, url: string) => {
      if (url === "/print") throw new ApiError(422, { code: "no_printer", message: "No printer" });
      return {};
    });
    o.enqueue({ method: "POST", url: "/print", label: "print", independent: true });
    o.enqueue({ method: "POST", url: "/b", label: "b" });
    await o.flush();
    const entries = o.useOutboxStore.getState().entries;
    expect(entries.map((e) => [e.url, e.status])).toEqual([["/print", "failed"]]);
    expect(sendJson.mock.calls.map((c) => c[1])).toEqual(["/print", "/b"]);
  });

  it("discard of a failed head while a run is finishing still lets later entries go", async () => {
    const o = await fresh();
    let release: () => void = () => {};
    sendJson.mockImplementation(async (_m: string, url: string) => {
      if (url === "/a") throw new ApiError(422, { code: "bad", message: "no" });
      if (url === "/x") await new Promise<void>((resolve) => (release = resolve));
      return {};
    });
    const bad = o.enqueue({ method: "POST", url: "/a", label: "a" });
    await o.flush();
    o.enqueue({ method: "POST", url: "/b", label: "b" });
    // Retry kicks off a run that fails on /a again; discard lands while that run is still awake.
    o.retry(bad.id);
    o.discard(bad.id);
    await o.flush();
    expect(sendJson.mock.calls.map((c) => c[1])).toContain("/b");
    expect(o.useOutboxStore.getState().entries).toEqual([]);
    release();
  });

  it("flush called while a run is in flight returns the same run and triggers one more pass", async () => {
    const o = await fresh();
    let release: () => void = () => {};
    sendJson.mockImplementation(
      (_m: string, url: string) =>
        new Promise((resolve) => {
          if (url === "/a") release = () => resolve({});
          else resolve({});
        }),
    );
    o.enqueue({ method: "POST", url: "/a", label: "a" });
    const first = o.flush();
    const second = o.flush();
    expect(second).toBe(first);
    o.enqueue({ method: "POST", url: "/b", label: "b" });
    release();
    await first;
    expect(sendJson.mock.calls.map((c) => c[1])).toEqual(["/a", "/b"]);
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

describe("useFlushOnLoad", () => {
  beforeEach(() => {
    localStorage.clear();
    sendJson.mockReset();
  });

  it("sends entries a previous session left behind when a surface mounts", async () => {
    let o = await fresh();
    sendJson.mockRejectedValue(new TypeError("offline"));
    o.enqueue({ method: "POST", url: "/left-over", label: "left over" });
    await o.flush();
    o = await fresh(); // reload: entry restored from storage, nothing sends it yet
    sendJson.mockReset();
    sendJson.mockResolvedValue({});
    expect(o.useOutboxStore.getState().entries).toHaveLength(1);
    expect(sendJson).not.toHaveBeenCalled();

    renderHook(() => o.useFlushOnLoad());
    await o.flush();
    expect(sendJson).toHaveBeenCalledTimes(1);
    expect(o.useOutboxStore.getState().entries).toEqual([]);
  });

  it("does nothing when the outbox is empty", async () => {
    const o = await fresh();
    renderHook(() => o.useFlushOnLoad());
    await o.flush();
    expect(sendJson).not.toHaveBeenCalled();
  });
});
