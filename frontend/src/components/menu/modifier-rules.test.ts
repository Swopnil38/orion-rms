import { describe, expect, it } from "vitest";

import type { ModifierGroup } from "@/lib/api/menu";

import { childGroupCandidates, groupToDraft, validateGroup, type GroupDraft } from "./modifier-rules";

const option = (key: string, name: string, priceDelta = "0", childGroupId = "") => ({
  key,
  name,
  priceDelta,
  childGroupId,
});

const draft = (overrides: Partial<GroupDraft> = {}): GroupDraft => ({
  name: "Temperature",
  min: "1",
  max: "1",
  options: [option("a", "Rare"), option("b", "Medium")],
  ...overrides,
});

describe("validateGroup (MNU-03)", () => {
  it("builds the API body with integer price deltas, including negative ones", () => {
    const { body } = validateGroup(
      draft({ options: [option("a", "Add bacon", "2.50", "g2"), option("b", "No bun", "-1")] }),
      "USD",
    );
    expect(body).toEqual({
      name: "Temperature",
      min_select: 1,
      max_select: 1,
      options: [
        { name: "Add bacon", price_delta: 250, child_group_ids: ["g2"] },
        { name: "No bun", price_delta: -100, child_group_ids: [] },
      ],
    });
  });

  it("requires max ≥ min, max ≥ 1 and min no greater than the number of options", () => {
    expect(validateGroup(draft({ min: "2", max: "1" }), "USD").errors.max).toBe("maxBelowMin");
    expect(validateGroup(draft({ min: "0", max: "0" }), "USD").errors.max).toBe("maxInvalid");
    expect(validateGroup(draft({ min: "3", max: "3" }), "USD").errors.min).toBe("minAboveOptions");
    expect(validateGroup(draft({ min: "1.5" }), "USD").errors.min).toBe("minInvalid");
    expect(validateGroup(draft({ options: [] }), "USD").errors.options).toBe("optionsRequired");
  });

  it("flags each bad option by its row key", () => {
    const { errors, body } = validateGroup(draft({ options: [option("a", ""), option("b", "Big", "1.234")] }), "USD");
    expect(body).toBeNull();
    expect(errors.optionErrors).toEqual({ a: { name: "optionNameRequired" }, b: { price: "priceInvalid" } });
  });

  it("keeps option ids so edits update rather than replace", () => {
    const group: ModifierGroup = {
      id: "g1",
      name: "Side",
      min_select: 0,
      max_select: 2,
      options: [{ id: "o1", name: "Fries", price_delta: { amount: 350, currency: "USD" }, child_group_ids: [] }],
    };
    let n = 0;
    const d = groupToDraft(group, "USD", () => `k${++n}`);
    expect(d.options[0]).toMatchObject({ id: "o1", priceDelta: "3.50" });
    expect(validateGroup(d, "USD").body?.options[0]).toEqual({
      id: "o1",
      name: "Fries",
      price_delta: 350,
      child_group_ids: [],
    });
  });
});

describe("childGroupCandidates", () => {
  it("allows one level of nesting only", () => {
    const groups = [
      { id: "a", name: "A", min_select: 0, max_select: 1, options: [] },
      {
        id: "b",
        name: "B",
        min_select: 0,
        max_select: 1,
        options: [{ id: "x", name: "X", price_delta: { amount: 0, currency: "USD" }, child_group_ids: ["a"] }],
      },
      { id: "c", name: "C", min_select: 0, max_select: 1, options: [] },
    ];
    expect(childGroupCandidates(groups, "a").map((g) => g.id)).toEqual(["c"]);
  });
});
