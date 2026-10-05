"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { parseSse } from "@/lib/assistant/sse";

import {
  ApiError,
  IDEMPOTENCY_HEADER,
  api,
  ensureCsrfCookie,
  readCookie,
  unwrap,
  type ApiErrorBody,
  type Schemas,
} from "./client";
import { uuid7 } from "@/lib/ids";

export type Conversation = Schemas["Conversation"];
export type ConversationDetail = Schemas["ConversationDetail"];
export type AssistantReply = Schemas["Reply"];
export type ToolCall = Schemas["ToolCall"];
export type Recommendation = Schemas["Recommendation"];

export const assistantKeys = {
  list: (loc: string) => ["locations", loc, "assistant", "conversations"] as const,
  detail: (loc: string, id: string) => ["locations", loc, "assistant", "conversations", id] as const,
  drafts: (loc: string) => ["locations", loc, "assistant", "drafts"] as const,
};

export function useConversations(loc: string) {
  return useQuery({
    queryKey: assistantKeys.list(loc),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/assistant/conversations", {
          params: { path: { location_id: loc } },
        }),
      ),
  });
}

export function useConversation(loc: string, id: string | null) {
  return useQuery({
    queryKey: assistantKeys.detail(loc, id ?? ""),
    enabled: id !== null,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/locations/{location_id}/assistant/conversations/{conversation_id}", {
          params: { path: { location_id: loc, conversation_id: id ?? "" } },
        }),
      ),
  });
}

export function useStartConversation(loc: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST("/api/v1/locations/{location_id}/assistant/conversations", {
          params: { path: { location_id: loc } },
          body: { title: "" },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: assistantKeys.list(loc) }),
  });
}

/** The assistant's drafts (alerts it created) that belong to one conversation. */
export function draftsOf(recs: readonly Recommendation[], conversationId: string): Recommendation[] {
  return recs.filter((rec) => {
    if (rec.source !== "assistant") return false;
    const evidence = rec.evidence as { conversation_id?: unknown } | null;
    return evidence?.conversation_id === conversationId;
  });
}

export function useDrafts(loc: string, conversationId: string | null) {
  return useQuery({
    queryKey: [...assistantKeys.drafts(loc), conversationId],
    enabled: conversationId !== null,
    queryFn: async () => {
      const page = unwrap(
        await api.GET("/api/v1/locations/{location_id}/alerts", {
          params: { path: { location_id: loc }, query: { status: "all" } },
        }),
      );
      return draftsOf(page.results, conversationId ?? "");
    },
  });
}

function useDecide(loc: string, action: "approve" | "dismiss") {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (recId: string) => {
      const params = { path: { location_id: loc, rec_id: recId } };
      return action === "approve"
        ? unwrap(await api.POST("/api/v1/locations/{location_id}/alerts/{rec_id}/approve", { params, body: {} }))
        : unwrap(
            await api.POST("/api/v1/locations/{location_id}/alerts/{rec_id}/dismiss", {
              params,
              body: { feedback: "" },
            }),
          );
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: assistantKeys.drafts(loc) }),
  });
}

export const useApproveDraft = (loc: string) => useDecide(loc, "approve");
export const useDismissDraft = (loc: string) => useDecide(loc, "dismiss");

export type AskHandlers = {
  onToolCall: (call: ToolCall) => void;
};

function errorFrom(status: number, text: string): ApiError {
  let body: { error?: ApiErrorBody } | undefined;
  try {
    body = text ? (JSON.parse(text) as { error?: ApiErrorBody }) : undefined;
  } catch {
    body = undefined;
  }
  return new ApiError(status, body?.error);
}

/**
 * Asks a question over the SSE endpoint, calling ``onToolCall`` as each lookup finishes, and
 * resolves with the final reply. When streaming is unavailable (no readable body, a proxy that
 * answers with something other than an event stream, or the stream could not be opened at all)
 * it falls back to the plain JSON endpoint, which returns the same reply.
 */
export async function askAssistant(
  loc: string,
  conversationId: string,
  text: string,
  { onToolCall }: AskHandlers,
  fetchImpl: typeof fetch = fetch,
): Promise<AssistantReply> {
  const base = `/api/v1/locations/${loc}/assistant/conversations/${conversationId}/messages`;
  await ensureCsrfCookie("");
  const headers = new Headers({ "Content-Type": "application/json" });
  const token = readCookie("csrftoken");
  if (token) headers.set("X-CSRFToken", token);
  const init = (accept: string): RequestInit => {
    const h = new Headers(headers);
    h.set("Accept", accept);
    // A stream is never replayed from a stored body, so only the JSON endpoint carries a key.
    if (accept === "application/json") h.set(IDEMPOTENCY_HEADER, uuid7());
    return { method: "POST", headers: h, credentials: "include", body: JSON.stringify({ text }) };
  };

  const fallback = async (): Promise<AssistantReply> => {
    // A fresh key: the streaming attempt never started a turn, so this is the first.
    const response = await fetchImpl(base, init("application/json"));
    const raw = await response.text();
    if (!response.ok) throw errorFrom(response.status, raw);
    return JSON.parse(raw) as AssistantReply;
  };

  let response: Response;
  try {
    response = await fetchImpl(`${base}/stream?format=event-stream`, init("text/event-stream"));
  } catch {
    return fallback();
  }
  if (!response.ok) throw errorFrom(response.status, await response.text());
  const type = response.headers.get("content-type") ?? "";
  if (!response.body || !type.includes("text/event-stream")) return fallback();

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let reply: AssistantReply | null = null;
  for (;;) {
    const { done, value } = await reader.read();
    if (value) buffer += decoder.decode(value, { stream: !done });
    const parsed = parseSse(buffer);
    buffer = parsed.rest;
    for (const event of parsed.events) {
      if (event.event === "tool_call") onToolCall(JSON.parse(event.data) as ToolCall);
      else if (event.event === "reply") reply = JSON.parse(event.data) as AssistantReply;
    }
    if (done) break;
  }
  if (!reply) throw new ApiError(502, { code: "stream_cut", message: "" });
  return reply;
}
