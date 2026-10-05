import { formatMinorForInput, parseMoneyInput } from "@/components/staff/money-input";

/** The audience rules a manager edits (GST-04). Consent is never a rule: the server always applies it. */
export interface RuleForm {
  minVisits: string;
  maxVisits: string;
  notVisitedDays: string;
  visitedWithinDays: string;
  minSpend: string;
  tagsAny: string;
  tier: string;
  churnRisk: boolean;
}

export const EMPTY_RULE_FORM: RuleForm = {
  minVisits: "",
  maxVisits: "",
  notVisitedDays: "",
  visitedWithinDays: "",
  minSpend: "",
  tagsAny: "",
  tier: "",
  churnRisk: false,
};

/** Rule keys this form edits. Any other key on a stored segment (a location filter) is kept as it was. */
const FORM_KEYS = [
  "min_visits",
  "max_visits",
  "not_visited_days",
  "visited_within_days",
  "min_lifetime_spend",
  "tags_any",
  "tier",
  "churn_risk",
] as const;

const asInt = (v: unknown): string => (typeof v === "number" && Number.isInteger(v) ? String(v) : "");

export function formFromRules(rules: Record<string, unknown>, currency: string): RuleForm {
  return {
    minVisits: asInt(rules.min_visits),
    maxVisits: asInt(rules.max_visits),
    notVisitedDays: asInt(rules.not_visited_days),
    visitedWithinDays: asInt(rules.visited_within_days),
    minSpend:
      typeof rules.min_lifetime_spend === "number" ? formatMinorForInput(rules.min_lifetime_spend, currency) : "",
    tagsAny: Array.isArray(rules.tags_any) ? rules.tags_any.filter((t) => typeof t === "string").join(", ") : "",
    tier: typeof rules.tier === "string" ? rules.tier : "",
    churnRisk: rules.churn_risk === true,
  };
}

export type RuleField = "minVisits" | "maxVisits" | "notVisitedDays" | "visitedWithinDays" | "minSpend";

export type RuleResult =
  { ok: true; rules: Record<string, unknown> } | { ok: false; errors: Partial<Record<RuleField, true>> };

const WHOLE = /^\d{1,6}$/;

/**
 * Builds the rules object the API takes: whole numbers stay whole, spend is parsed into minor units
 * without floats, empty fields are left out, and rules the form does not know are carried over.
 */
export function rulesFromForm(form: RuleForm, currency: string, previous: Record<string, unknown> = {}): RuleResult {
  const rules: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(previous)) {
    if (!(FORM_KEYS as readonly string[]).includes(key)) rules[key] = value;
  }
  const errors: Partial<Record<RuleField, true>> = {};
  const whole = (field: RuleField, key: string, text: string) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    if (!WHOLE.test(trimmed)) errors[field] = true;
    else rules[key] = Number(trimmed);
  };
  whole("minVisits", "min_visits", form.minVisits);
  whole("maxVisits", "max_visits", form.maxVisits);
  whole("notVisitedDays", "not_visited_days", form.notVisitedDays);
  whole("visitedWithinDays", "visited_within_days", form.visitedWithinDays);
  if (form.minSpend.trim()) {
    const spend = parseMoneyInput(form.minSpend, currency);
    if (spend === null) errors.minSpend = true;
    else rules.min_lifetime_spend = spend;
  }
  const tags = form.tagsAny
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);
  if (tags.length) rules.tags_any = tags;
  if (form.tier) rules.tier = form.tier;
  if (form.churnRisk) rules.churn_risk = true;
  if (
    typeof rules.min_visits === "number" &&
    typeof rules.max_visits === "number" &&
    rules.min_visits > rules.max_visits
  ) {
    errors.maxVisits = true;
  }
  return Object.keys(errors).length ? { ok: false, errors } : { ok: true, rules };
}

/** One entry per active rule, for a plain-words summary: `{key, value}` with the i18n key under `rule.<key>`. */
export function describeRules(rules: Record<string, unknown>): { key: string; value: string | number }[] {
  const out: { key: string; value: string | number }[] = [];
  const push = (key: string, value: unknown) => {
    if (typeof value === "number" || typeof value === "string") out.push({ key, value });
  };
  push("min_visits", rules.min_visits);
  push("max_visits", rules.max_visits);
  push("not_visited_days", rules.not_visited_days);
  push("visited_within_days", rules.visited_within_days);
  push("min_lifetime_spend", rules.min_lifetime_spend);
  push("tier", rules.tier);
  if (Array.isArray(rules.tags_any) && rules.tags_any.length)
    out.push({ key: "tags_any", value: rules.tags_any.join(", ") });
  if (rules.churn_risk === true) out.push({ key: "churn_risk", value: 1 });
  if (rules.last_visit_location_id) out.push({ key: "last_visit_location_id", value: 1 });
  return out;
}
