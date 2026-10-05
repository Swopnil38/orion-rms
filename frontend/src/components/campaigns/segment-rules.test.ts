import { describe, expect, it } from "vitest";

import { SMS_MAX_BODY, campaignTone, validateCampaign } from "./campaign-logic";
import { EMPTY_RULE_FORM, describeRules, formFromRules, rulesFromForm } from "./segment-rules";

describe("segment rules (GST-04)", () => {
  it("builds the PRD example: visited 3+ times, not in 45 days", () => {
    const result = rulesFromForm({ ...EMPTY_RULE_FORM, minVisits: "3", notVisitedDays: "45" }, "USD");
    expect(result).toEqual({ ok: true, rules: { min_visits: 3, not_visited_days: 45 } });
  });

  it("parses spend into minor units and tags into a list, leaving empty fields out", () => {
    const result = rulesFromForm(
      { ...EMPTY_RULE_FORM, minSpend: "250.50", tagsAny: " vip, wine ,, ", tier: "Gold", churnRisk: true },
      "USD",
    );
    expect(result).toEqual({
      ok: true,
      rules: { min_lifetime_spend: 25_050, tags_any: ["vip", "wine"], tier: "Gold", churn_risk: true },
    });
  });

  it("flags non-whole numbers, bad money and a maximum below the minimum", () => {
    const result = rulesFromForm(
      { ...EMPTY_RULE_FORM, minVisits: "5", maxVisits: "2", notVisitedDays: "1.5", minSpend: "abc" },
      "USD",
    );
    expect(result).toEqual({ ok: false, errors: { notVisitedDays: true, minSpend: true, maxVisits: true } });
  });

  it("carries over rules the form does not edit, such as a location filter from Pulse", () => {
    const stored = { churn_risk: true, last_visit_location_id: "loc-1" };
    const form = formFromRules(stored, "USD");
    expect(form.churnRisk).toBe(true);
    const result = rulesFromForm({ ...form, churnRisk: false }, "USD", stored);
    expect(result).toEqual({ ok: true, rules: { last_visit_location_id: "loc-1" } });
  });

  it("round-trips stored rules through the form", () => {
    const stored = { min_visits: 3, not_visited_days: 45, min_lifetime_spend: 10_000, tags_any: ["vip"], tier: "Gold" };
    const result = rulesFromForm(formFromRules(stored, "USD"), "USD");
    expect(result).toEqual({ ok: true, rules: stored });
  });

  it("describes only the active rules", () => {
    expect(describeRules({})).toEqual([]);
    expect(describeRules({ min_visits: 3, churn_risk: true, tags_any: ["a", "b"] })).toEqual([
      { key: "min_visits", value: 3 },
      { key: "tags_any", value: "a, b" },
      { key: "churn_risk", value: 1 },
    ]);
  });
});

describe("campaign drafts (GST-04)", () => {
  const ok = {
    name: "We miss you",
    segmentId: "s1",
    channel: "email" as const,
    subject: "Hi",
    body: "Hello {first_name}",
  };

  it("accepts a complete email and a complete text", () => {
    expect(validateCampaign(ok)).toEqual({});
    expect(validateCampaign({ ...ok, channel: "sms", subject: "" })).toEqual({});
  });

  it("asks for what is missing", () => {
    expect(validateCampaign({ ...ok, name: " ", segmentId: "", subject: "", body: "" })).toEqual({
      name: "nameRequired",
      segmentId: "segmentRequired",
      subject: "subjectRequired",
      body: "bodyRequired",
    });
  });

  it("limits text messages to the server's length", () => {
    const long = "x".repeat(SMS_MAX_BODY + 1);
    expect(validateCampaign({ ...ok, channel: "sms", body: long }).body).toBe("smsTooLong");
    expect(validateCampaign({ ...ok, channel: "email", body: long }).body).toBeUndefined();
  });

  it("colours statuses so a draft stands out from sent", () => {
    expect(campaignTone("sent")).toBe("success");
    expect(campaignTone("scheduled")).toBe("info");
    expect(campaignTone("cancelled")).toBe("neutral");
    expect(campaignTone("draft")).toBe("warning");
  });
});
