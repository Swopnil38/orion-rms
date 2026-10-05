import { describe, expect, it } from "vitest";

import { parseMarkdown } from "./markdown";

describe("assistant markdown", () => {
  it("keeps HTML and links as plain text runs", () => {
    const blocks = parseMarkdown('<img src=x onerror="alert(1)"> [click](javascript:alert(1)) <script>x</script>');
    expect(blocks).toHaveLength(1);
    const block = blocks[0];
    if (block.kind !== "paragraph") throw new Error("expected a paragraph");
    expect(block.inline.every((run) => run.kind === "text")).toBe(true);
    expect(block.inline.map((r) => r.text).join("")).toContain("<script>x</script>");
  });

  it("renders bold, code, lists and headings", () => {
    const blocks = parseMarkdown(
      "## Sales\nTotal was **$1,200** on `2026-10-04`.\n\n- one\n- two\n\n1. first\n2. second",
    );
    expect(blocks.map((b) => b.kind)).toEqual(["heading", "paragraph", "list", "list"]);
    const list = blocks[2];
    expect(list.kind === "list" && list.items).toHaveLength(2);
    const ordered = blocks[3];
    expect(ordered.kind === "list" && ordered.ordered).toBe(true);
  });
});
