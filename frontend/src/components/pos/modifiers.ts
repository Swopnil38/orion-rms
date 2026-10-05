import type { Schemas } from "@/lib/api/client";

export type ModifierGroup = Schemas["ModifierGroup"];
export type ModifierPick = { option_id: string; children?: { option_id: string }[] };

/**
 * Modifier choices for one item. Keys are a group id (top level) or "<parentOptionId>/<groupId>"
 * for a child group opened by a chosen option (nesting is one level, MNU-03).
 */
export type Selection = Record<string, string[]>;

export function childKey(parentOptionId: string, groupId: string): string {
  return `${parentOptionId}/${groupId}`;
}

export interface GroupProblem {
  key: string;
  group: ModifierGroup;
  kind: "min" | "max";
}

function groupIndex(groups: ModifierGroup[]): Map<string, ModifierGroup> {
  return new Map(groups.map((g) => [g.id, g]));
}

function findOption(group: ModifierGroup, optionId: string) {
  return group.options.find((o) => o.id === optionId);
}

/** Every group the guest must answer, in display order: item groups, then child groups of picks. */
export function visibleGroups(
  groupIds: string[],
  groups: ModifierGroup[],
  selection: Selection,
): { key: string; group: ModifierGroup; depth: number; parentOptionId?: string }[] {
  const index = groupIndex(groups);
  const out: { key: string; group: ModifierGroup; depth: number; parentOptionId?: string }[] = [];
  for (const id of groupIds) {
    const group = index.get(id);
    if (!group) continue;
    out.push({ key: id, group, depth: 0 });
    for (const optionId of selection[id] ?? []) {
      const option = findOption(group, optionId);
      for (const childId of option?.child_group_ids ?? []) {
        const child = index.get(childId);
        if (child) out.push({ key: childKey(optionId, childId), group: child, depth: 1, parentOptionId: optionId });
      }
    }
  }
  return out;
}

/** Select or unselect an option. Single-choice groups behave like radio buttons. */
export function toggleOption(selection: Selection, key: string, group: ModifierGroup, optionId: string): Selection {
  const current = selection[key] ?? [];
  let nextIds: string[];
  if (current.includes(optionId)) nextIds = current.filter((id) => id !== optionId);
  else if (group.max_select === 1) nextIds = [optionId];
  else if (group.max_select > 0 && current.length >= group.max_select) return selection;
  else nextIds = [...current, optionId];
  const next: Selection = { ...selection, [key]: nextIds };
  // Dropping an option drops the answers to the child groups it opened.
  for (const removed of current.filter((id) => !nextIds.includes(id))) {
    for (const k of Object.keys(next)) if (k.startsWith(`${removed}/`)) delete next[k];
  }
  return next;
}

/** Groups whose min/max is not met; the same rule the server enforces (menu.resolve_modifiers). */
export function problems(groupIds: string[], groups: ModifierGroup[], selection: Selection): GroupProblem[] {
  return visibleGroups(groupIds, groups, selection).flatMap(({ key, group }): GroupProblem[] => {
    const count = (selection[key] ?? []).length;
    if (count < group.min_select) return [{ key, group, kind: "min" }];
    if (group.max_select > 0 && count > group.max_select) return [{ key, group, kind: "max" }];
    return [];
  });
}

/** The request shape for ``POST .../items`` (``modifiers``). */
export function toPicks(groupIds: string[], groups: ModifierGroup[], selection: Selection): ModifierPick[] {
  const index = groupIndex(groups);
  const picks: ModifierPick[] = [];
  for (const id of groupIds) {
    const group = index.get(id);
    if (!group) continue;
    for (const optionId of selection[id] ?? []) {
      const option = findOption(group, optionId);
      const children = (option?.child_group_ids ?? []).flatMap((childId) =>
        (selection[childKey(optionId, childId)] ?? []).map((cid) => ({ option_id: cid })),
      );
      picks.push(children.length ? { option_id: optionId, children } : { option_id: optionId });
    }
  }
  return picks;
}

/** Display names and price deltas for picks (for the optimistic line before the server answers). */
export function describePicks(
  picks: ModifierPick[],
  groups: ModifierGroup[],
): { option_id: string; group_id: string; name: string; price_delta: number; parent: string | null }[] {
  const options = new Map<string, { groupId: string; name: string; delta: number }>();
  for (const g of groups) {
    for (const o of g.options) options.set(o.id, { groupId: g.id, name: o.name, delta: o.price_delta.amount });
  }
  const out: { option_id: string; group_id: string; name: string; price_delta: number; parent: string | null }[] = [];
  const add = (id: string, parent: string | null) => {
    const o = options.get(id);
    out.push({ option_id: id, group_id: o?.groupId ?? "", name: o?.name ?? "", price_delta: o?.delta ?? 0, parent });
  };
  for (const pick of picks) {
    add(pick.option_id, null);
    for (const child of pick.children ?? []) add(child.option_id, pick.option_id);
  }
  return out;
}
