"use client";

/**
 * The single realtime socket (Architecture §7.4): one WebSocket per tab at /ws/, reconnects with
 * backoff and re-subscribes. Listeners get every event of the topics they subscribed to.
 */

export interface RealtimeEvent {
  topic: string;
  event: string;
  data: Record<string, unknown>;
}

type Listener = (event: RealtimeEvent) => void;
type StatusListener = (connected: boolean) => void;

const PING_MS = 25_000;
const MAX_BACKOFF_MS = 15_000;

class RealtimeClient {
  private socket: WebSocket | null = null;
  private readonly subscriptions = new Map<string, Set<Listener>>(); // "location:topic" -> listeners
  private readonly statusListeners = new Set<StatusListener>();
  private attempts = 0;
  private ping: ReturnType<typeof setInterval> | null = null;
  private retry: ReturnType<typeof setTimeout> | null = null;
  connected = false;

  subscribe(locationId: string, topic: string, listener: Listener): () => void {
    const key = `${locationId}:${topic}`;
    const listeners = this.subscriptions.get(key) ?? new Set<Listener>();
    const isNew = listeners.size === 0;
    listeners.add(listener);
    this.subscriptions.set(key, listeners);
    this.ensureOpen();
    if (isNew && this.connected) this.send({ type: "subscribe", location_id: locationId, topic });
    return () => {
      listeners.delete(listener);
      if (listeners.size === 0) this.subscriptions.delete(key);
      if (this.subscriptions.size === 0) this.close();
    };
  }

  onStatus(listener: StatusListener): () => void {
    this.statusListeners.add(listener);
    return () => this.statusListeners.delete(listener);
  }

  private setConnected(value: boolean) {
    this.connected = value;
    for (const l of this.statusListeners) l(value);
  }

  private send(message: Record<string, unknown>) {
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify(message));
  }

  private ensureOpen() {
    if (this.socket || this.retry || typeof window === "undefined") return;
    const scheme = window.location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${scheme}://${window.location.host}/ws/`);
    this.socket = socket;
    socket.onopen = () => {
      this.attempts = 0;
      this.setConnected(true);
      for (const key of this.subscriptions.keys()) {
        const [locationId, topic] = key.split(":");
        this.send({ type: "subscribe", location_id: locationId, topic });
      }
      this.ping = setInterval(() => this.send({ type: "ping" }), PING_MS);
    };
    socket.onmessage = (message: MessageEvent<string>) => {
      let payload: unknown;
      try {
        payload = JSON.parse(message.data);
      } catch {
        return;
      }
      if (!isEvent(payload)) return;
      for (const [key, listeners] of this.subscriptions) {
        if (key.endsWith(`:${payload.topic}`)) for (const l of listeners) l(payload);
      }
    };
    socket.onclose = () => {
      this.socket = null;
      if (this.ping) clearInterval(this.ping);
      this.ping = null;
      this.setConnected(false);
      if (this.subscriptions.size === 0) return;
      const delay = Math.min(MAX_BACKOFF_MS, 500 * 2 ** this.attempts++);
      this.retry = setTimeout(() => {
        this.retry = null;
        this.ensureOpen();
      }, delay);
    };
  }

  private close() {
    if (this.retry) clearTimeout(this.retry);
    this.retry = null;
    this.socket?.close();
    this.socket = null;
  }
}

function isEvent(value: unknown): value is RealtimeEvent {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return v.type === "event" && typeof v.topic === "string" && typeof v.event === "string";
}

let client: RealtimeClient | null = null;

export function realtime(): RealtimeClient {
  client ??= new RealtimeClient();
  return client;
}
