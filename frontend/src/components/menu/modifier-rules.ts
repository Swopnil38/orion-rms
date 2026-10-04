import type { ModifierGroup, ModifierGroupWrite } from "@/lib/api/menu";
import { formatMinorForInput, parseMoneyInput } from "@/lib/backoffice/decimal";

export interface OptionDraft {
  key: string;
  id?: string;
  name: string;
  priceDelta: string;
  childGroupId: string;
}

export interface GroupDraft {
  name: string;
  min: string;
  max: string;
  options: OptionDraft[];
}

export type GroupErrorKey =
  | "nameRequired"
  | "minInvalid"
  | "maxInvalid"
  | "maxBelowMin"
  | "optionsRequired"
  | "minAboveOptions"
  | "optionNameRequired"
  | "priceInvalid";

export interface GroupErrors {
  name?: GroupErrorKey;
  min?: GroupErrorKey;
  max?: GroupErrorKey;
  options?: GroupErrorKey;
  optionErrors: Record<string, { name?: GroupErrorKey; price?: GroupErrorKey }>;
}

const WHOLE = /^\d+$/;

export function groupToDraft(group: ModifierGroup | null, currency: string, key: () => string): GroupDraft {
  return {
    name: group?.name ?? "",
    min: String(group?.min_select ?? 0),
    max: String(group?.max_select ?? 1),
    options: (group?.options ?? []).map((o) => ({
      key: key(),
      id: o.id,
      name: o.name,
      priceDelta: formatMinorForInput(o.price_delta.amount, currency),
      childGroupId: o.child_group_ids[0] ?? "",
    })),
  };
}

/**
 * MNU-03 rules checked before saving (the server checks again): a name, whole-number min/max with
 * max ≥ min and max ≥ 1, at least one option, min not above the number of options, and a valid
 * price delta (may be negative) on each option.
 */
export function validateGroup(
  draft: GroupDraft,
  currency: string,
): { errors: GroupErrors; body: ModifierGroupWrite | null } {
  const errors: GroupErrors = { optionErrors: {} };
  if (!draft.name.trim()) errors.name = "nameRequired";
  const min = WHOLE.test(draft.min.trim()) ? Number(draft.min) : null;
  const max = WHOLE.test(draft.max.trim()) ? Number(draft.max) : null;
  if (min === null) errors.min = "minInvalid";
  if (max === null || max < 1) errors.max = "maxInvalid";
  else if (min !== null && max < min) errors.max = "maxBelowMin";
  if (draft.options.length === 0) errors.options = "optionsRequired";
  else if (min !== null && min > draft.options.length) errors.min = "minAboveOptions";

  const options: ModifierGroupWrite["options"] = [];
  for (const option of draft.options) {
    const optionErrors: { name?: GroupErrorKey; price?: GroupErrorKey } = {};
    if (!option.name.trim()) optionErrors.name = "optionNameRequired";
    const delta =
      option.priceDelta.trim() === "" ? 0 : parseMoneyInput(option.priceDelta, currency, { allowNegative: true });
    if (delta === null) optionErrors.price = "priceInvalid";
    if (optionErrors.name || optionErrors.price) errors.optionErrors[option.key] = optionErrors;
    options.push({
      ...(option.id ? { id: option.id } : {}),
      name: option.name.trim(),
      price_delta: delta ?? 0,
      child_group_ids: option.childGroupId ? [option.childGroupId] : [],
    });
  }
  const invalid =
    errors.name || errors.min || errors.max || errors.options || Object.keys(errors.optionErrors).length > 0;
  if (invalid || min === null || max === null) return { errors, body: null };
  return { errors, body: { name: draft.name.trim(), min_select: min, max_select: max, options } };
}

/** Groups an option may open: not this group, and not a group that itself opens others (one level). */
export function childGroupCandidates(groups: ModifierGroup[], currentId: string | undefined): ModifierGroup[] {
  return groups.filter((g) => g.id !== currentId && g.options.every((o) => o.child_group_ids.length === 0));
}
