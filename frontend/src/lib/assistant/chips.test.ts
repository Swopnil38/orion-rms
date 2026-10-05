import { describe, expect, it } from "vitest";

import { chipsByMessage } from "./chips";

const call = (id: string, message_id: string, at: string) => ({ id, message_id, created_at: at });

describe("chipsByMessage", () => {
  it("attaches lookups of a tool-only turn to the answer they led to", () => {
    const answers = [{ id: "a1", created_at: "2026-10-05T10:00:05Z" }];
    const { byMessage, trailing } = chipsByMessage(answers, [call("c1", "hidden", "2026-10-05T10:00:02Z")]);
    expect(byMessage.get("a1")?.map((c) => c.id)).toEqual(["c1"]);
    expect(trailing).toEqual([]);
  });

  it("keeps a lookup with its own answer and reports ones after the last answer", () => {
    const answers = [
      { id: "a1", created_at: "2026-10-05T10:00:05Z" },
      { id: "a2", created_at: "2026-10-05T10:05:05Z" },
    ];
    const { byMessage, trailing } = chipsByMessage(answers, [
      call("c1", "a1", "2026-10-05T10:00:05Z"),
      call("c2", "hidden", "2026-10-05T10:05:01Z"),
      call("c3", "hidden", "2026-10-05T10:09:00Z"),
    ]);
    expect(byMessage.get("a1")?.map((c) => c.id)).toEqual(["c1"]);
    expect(byMessage.get("a2")?.map((c) => c.id)).toEqual(["c2"]);
    expect(trailing.map((c) => c.id)).toEqual(["c3"]);
  });
});
