"use client";

import { useEffect } from "react";
import { create } from "zustand";

import { ApiError, sendJson } from "@/lib/api/client";
import { uuid7 } from "@/lib/ids";

/**
 * Offline outbox (POS-09, Architecture §7.3). POS/KDS/Host writes are queued here with a client
 * id and a stable Idempotency-Key, persisted on the device, and sent in order. A network error,
 * 5xx, 408 or 429 retries with backoff; any other error stops the queue at that entry so later
 * writes that depend on it are not sent out of order, and the entry waits for a person.
 */

export interface OutboxEntry {
  id: string;
  key: string;
  method: "POST" | "PUT" | "PATCH" | "DELETE";
  url: string;
  body?: unknown;
  /** Short human description, e.g. "Send table 12". */
  label: string;
  /** Groups entries (e.g. by check id) so screens can show what is still syncing. */
  group?: string;
  /**
   * Nothing else depends on this write (a print job): if the server refuses it, it waits for a
   * person without holding back the entries queued after it.
   */
  independent?: boolean;
  createdAt: number;
  attempts: number;
  status: "pending" | "failed";
  error?: { status: number; code: string; message: string };
}

export interface OutboxState {
  entries: OutboxEntry[];
  syncing: boolean;
}

const STORAGE_KEY = "orion.outbox.v1";
const MAX_BACKOFF_MS = 30_000;

function load(): OutboxEntry[] {
  try {
    const raw = globalThis.localStorage?.getItem(STORAGE_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? (parsed as OutboxEntry[]) : [];
  } catch {
    return [];
  }
}

function save(entries: OutboxEntry[]) {
  try {
    globalThis.localStorage?.setItem(STORAGE_KEY, JSON.stringify(entries));
  } catch {
    // Storage full or blocked: entries stay in memory for this tab.
  }
}

export const useOutboxStore = create<OutboxState>(() => ({ entries: load(), syncing: false }));

function setEntries(update: (entries: OutboxEntry[]) => OutboxEntry[]) {
  const entries = update(useOutboxStore.getState().entries);
  save(entries);
  useOutboxStore.setState({ entries });
}

type SyncedListener = (entry: OutboxEntry, result: unknown) => void;
const syncedListeners = new Set<SyncedListener>();

/** Called after each entry is accepted by the server (e.g. to invalidate queries). */
export function onSynced(listener: SyncedListener): () => void {
  syncedListeners.add(listener);
  return () => syncedListeners.delete(listener);
}

export function isRetryable(error: unknown): boolean {
  if (!(error instanceof ApiError)) return true; // network failure
  // request_in_progress: the same idempotency key is still being processed (e.g. replay after reload).
  return error.status >= 500 || error.status === 408 || error.status === 429 || error.code === "request_in_progress";
}

let retryTimer: ReturnType<typeof setTimeout> | null = null;
let flushing: Promise<void> | null = null;

/** Queue a write and try to send it right away. Returns the entry (its id is the client id). */
export function enqueue(
  entry: Pick<OutboxEntry, "method" | "url" | "label"> &
    Partial<Pick<OutboxEntry, "id" | "body" | "group" | "independent">>,
): OutboxEntry {
  const full: OutboxEntry = {
    id: entry.id ?? uuid7(),
    key: uuid7(),
    method: entry.method,
    url: entry.url,
    body: entry.body,
    label: entry.label,
    group: entry.group,
    independent: entry.independent,
    createdAt: Date.now(),
    attempts: 0,
    status: "pending",
  };
  setEntries((entries) => [...entries, full]);
  void flush();
  return full;
}

let flushRequested = false;

/**
 * Send queued entries in order. Calling it while a run is in progress does not get lost: the run
 * goes round again when it ends, so a retry or discard made while an earlier send was failing still
 * gets its turn instead of waiting for the next timer or reload.
 */
export function flush(): Promise<void> {
  if (flushing) {
    flushRequested = true;
    return flushing;
  }
  flushing = (async () => {
    let backedOff: boolean;
    do {
      flushRequested = false;
      backedOff = await run();
      // A run that ended in a retryable failure has scheduled its own retry with backoff: asking
      // again must not hammer a server that is down.
    } while (flushRequested && !backedOff);
  })().finally(() => {
    flushing = null;
  });
  return flushing;
}

/** Sends whatever a previous session left in the outbox, once, when a POS/KDS/Host surface mounts. */
export function useFlushOnLoad() {
  useEffect(() => {
    void flush();
  }, []);
}

/** Resolves true when the run stopped on a retryable failure and scheduled a backed-off retry. */
async function run(): Promise<boolean> {
  useOutboxStore.setState({ syncing: true });
  try {
    for (;;) {
      // A refused write stops the queue so later writes that depend on it are not sent out of
      // order; a refused independent one (a print job) is stepped over.
      const next = useOutboxStore.getState().entries.find((e) => !(e.status === "failed" && e.independent));
      if (!next || next.status === "failed") return false;
      try {
        const result = await sendJson(next.method, next.url, next.body, next.key);
        setEntries((entries) => entries.filter((e) => e.id !== next.id));
        for (const l of syncedListeners) l(next, result);
      } catch (error) {
        if (isRetryable(error)) {
          const attempts = next.attempts + 1;
          setEntries((entries) => entries.map((e) => (e.id === next.id ? { ...e, attempts } : e)));
          scheduleRetry(Math.min(MAX_BACKOFF_MS, 1000 * 2 ** Math.min(attempts, 5)));
          return true;
        }
        const e = error as ApiError;
        setEntries((entries) =>
          entries.map((x) =>
            x.id === next.id
              ? { ...x, status: "failed", error: { status: e.status, code: e.code, message: e.message } }
              : x,
          ),
        );
        return false;
      }
    }
  } finally {
    useOutboxStore.setState({ syncing: false });
  }
}

function scheduleRetry(ms: number) {
  if (retryTimer) clearTimeout(retryTimer);
  retryTimer = setTimeout(() => {
    retryTimer = null;
    void flush();
  }, ms);
}

/** Try a failed entry again (same idempotency key, so it can't apply twice). */
export function retry(id: string) {
  setEntries((entries) => entries.map((e) => (e.id === id ? { ...e, status: "pending", error: undefined } : e)));
  void flush();
}

/** Drop a failed entry a person decided not to send. */
export function discard(id: string) {
  setEntries((entries) => entries.filter((e) => e.id !== id));
  void flush();
}

if (typeof window !== "undefined") {
  window.addEventListener("online", () => void flush());
  window.addEventListener("storage", (event) => {
    if (event.key === STORAGE_KEY) useOutboxStore.setState({ entries: load() });
  });
}

/** Pending and failed counts, optionally for one group. */
export function useOutbox(group?: string) {
  const entries = useOutboxStore((s) => s.entries);
  const syncing = useOutboxStore((s) => s.syncing);
  const mine = group ? entries.filter((e) => e.group === group) : entries;
  return {
    entries: mine,
    pending: mine.filter((e) => e.status === "pending").length,
    failed: mine.filter((e) => e.status === "failed"),
    syncing,
  };
}
