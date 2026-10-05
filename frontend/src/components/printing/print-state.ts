import type { OutboxEntry } from "@/lib/offline/outbox";

/** What a print button shows (POS-07): every async action has all four states. */
export type PrintState =
  | { kind: "idle" }
  | { kind: "sending" }
  | { kind: "offline" }
  | { kind: "sent" }
  | { kind: "error"; entryId: string; message: string };

/**
 * State of one document's print request from its outbox entries and connectivity.
 * A refused entry wins (it needs a person); otherwise a waiting entry is "offline" when the device
 * has no connection and "sending" when it has; no entry means idle, or "sent" right after it synced.
 */
export function printState(entries: readonly OutboxEntry[], online: boolean, justSent: boolean): PrintState {
  const failed = entries.find((e) => e.status === "failed");
  if (failed) return { kind: "error", entryId: failed.id, message: failed.error?.message ?? "" };
  if (entries.length > 0) return online ? { kind: "sending" } : { kind: "offline" };
  return justSent ? { kind: "sent" } : { kind: "idle" };
}
