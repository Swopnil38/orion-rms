import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { askAssistant, draftsOf, type AssistantReply, type Recommendation, type ToolCall } from "./assistant";
import { ApiError } from "./client";

const reply = {
  conversation_id: "c1",
  message: { id: "m1", role: "assistant", text: "Sales were steady.", stop_reason: "end_turn", created_at: "t" },
  tool_calls: [],
  usage: { tokens_in: 1, tokens_out: 1 },
} satisfies AssistantReply;

const call = {
  id: "t1",
  message_id: "m0",
  name: "sales_summary",
  input: { start: "2026-10-04", end: "2026-10-04" },
  error: "",
  duration_ms: 3,
  created_at: "t",
} satisfies ToolCall;

function sse(...chunks: string[]): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "content-type": "text/event-stream" } });
}

beforeEach(() => {
  document.cookie = "csrftoken=tok";
});
afterEach(() => {
  document.cookie = "csrftoken=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
});

describe("askAssistant (AI-ASSIST-01 streaming)", () => {
  it("reports tool calls as they arrive and resolves with the reply, even when events are split across chunks", async () => {
    const event = `event: tool_call\ndata: ${JSON.stringify(call)}\n\n`;
    const final = `event: reply\ndata: ${JSON.stringify(reply)}\n\n`;
    const fetchMock = vi.fn(async () => sse(event.slice(0, 20), event.slice(20) + final.slice(0, 5), final.slice(5)));
    const seen: ToolCall[] = [];
    const result = await askAssistant("loc", "c1", "How were sales?", { onToolCall: (c) => seen.push(c) }, fetchMock);
    expect(seen).toEqual([call]);
    expect(result.message.text).toBe("Sales were steady.");
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/assistant/conversations/c1/messages/stream");
    expect(new Headers(init.headers).get("X-CSRFToken")).toBe("tok");
    // The idempotency middleware stores response bodies, which a stream does not have.
    expect(new Headers(init.headers).get("Idempotency-Key")).toBeNull();
  });

  it("falls back to the JSON endpoint when the server does not stream", async () => {
    const fetchMock = vi.fn(async (url: string) =>
      url.includes("/stream")
        ? new Response("<html>", { status: 200, headers: { "content-type": "text/html" } })
        : Response.json(reply),
    );
    const result = await askAssistant(
      "loc",
      "c1",
      "Hi",
      { onToolCall: () => {} },
      fetchMock as unknown as typeof fetch,
    );
    expect(result.message.id).toBe("m1");
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(String(fetchMock.mock.calls[1][0])).not.toContain("/stream");
  });

  it("falls back when the stream cannot be opened at all", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (url.includes("/stream")) throw new TypeError("network");
      return Response.json(reply);
    });
    const result = await askAssistant(
      "loc",
      "c1",
      "Hi",
      { onToolCall: () => {} },
      fetchMock as unknown as typeof fetch,
    );
    expect(result.message.text).toBe("Sales were steady.");
  });

  it("does not retry on an API error and surfaces the server's plain words", async () => {
    const body = {
      error: {
        code: "permission_denied",
        message: "You can't use the ORION Assistant here.",
        fields: {},
        request_id: "r1",
      },
    };
    const fetchMock = vi.fn(async () => Response.json(body, { status: 403 }));
    await expect(askAssistant("loc", "c1", "Hi", { onToolCall: () => {} }, fetchMock)).rejects.toMatchObject({
      status: 403,
      message: "You can't use the ORION Assistant here.",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("reports a stream that ends without a reply", async () => {
    const fetchMock = vi.fn(async () => sse(`event: tool_call\ndata: ${JSON.stringify(call)}\n\n`));
    const error = await askAssistant("loc", "c1", "Hi", { onToolCall: () => {} }, fetchMock).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("stream_cut");
  });
});

describe("draftsOf", () => {
  const rec = (id: string, source: string, conversation: unknown) =>
    ({ id, source, evidence: { conversation_id: conversation } }) as unknown as Recommendation;
  it("keeps only this conversation's assistant drafts", () => {
    const list = [rec("a", "assistant", "c1"), rec("b", "assistant", "c2"), rec("c", "atlas", "c1")];
    expect(draftsOf(list, "c1").map((r) => r.id)).toEqual(["a"]);
  });
});
