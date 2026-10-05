import { describe, expect, it } from "vitest";

import { parseSse } from "./sse";

describe("parseSse", () => {
  it("returns whole events and keeps the unfinished tail", () => {
    const first = parseSse('event: tool_call\ndata: {"name":"sales_summary"}\n\nevent: rep');
    expect(first.events).toEqual([{ event: "tool_call", data: '{"name":"sales_summary"}' }]);
    const second = parseSse(first.rest + 'ly\ndata: {"a":1}\n\n');
    expect(second.events).toEqual([{ event: "reply", data: '{"a":1}' }]);
    expect(second.rest).toBe("");
  });

  it("handles CRLF and comments", () => {
    const { events } = parseSse(": ping\r\n\r\nevent: reply\r\ndata: {}\r\n\r\n");
    expect(events).toEqual([{ event: "reply", data: "{}" }]);
  });
});
