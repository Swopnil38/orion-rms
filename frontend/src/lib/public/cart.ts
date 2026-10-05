import type { CartIn, MenuGroup, MenuItem } from "@/lib/api/public";
import {
  describePicks,
  problems,
  toPicks,
  visibleGroups,
  type ModifierPick,
  type Selection,
} from "@/components/pos/modifiers";

/** The guest's cart for a table (FOH-06). Prices shown here are a convenience; the server prices the order. */

export interface CartLine {
  /** Local id for the React key and for removing the line. */
  key: string;
  item: MenuItem;
  quantity: number;
  selection: Selection;
  notes: string;
  allergy: string;
}

export const MAX_LINE_QUANTITY = 20;
export const MAX_CART_LINES = 20;

/** Allergen and dietary keys the server accepts for menu filters (apps/menu Allergen, DietaryTag). */
export const ALLERGEN_KEYS = [
  "celery",
  "gluten",
  "crustaceans",
  "eggs",
  "fish",
  "lupin",
  "milk",
  "molluscs",
  "mustard",
  "tree_nuts",
  "peanuts",
  "sesame",
  "soy",
  "sulphites",
] as const;

export const DIETARY_KEYS = [
  "vegan",
  "vegetarian",
  "gluten_free",
  "dairy_free",
  "halal",
  "kosher",
  "nut_free",
] as const;

export function picksFor(item: MenuItem, groups: MenuGroup[], selection: Selection): ModifierPick[] {
  return toPicks(item.modifier_group_ids, groups, selection);
}

/** Price of one unit: the item plus every chosen option, including child options. */
export function unitPrice(item: MenuItem, groups: MenuGroup[], selection: Selection): number {
  const extras = describePicks(picksFor(item, groups, selection), groups).reduce((sum, p) => sum + p.price_delta, 0);
  return item.price.amount + extras;
}

export function lineTotal(line: CartLine, groups: MenuGroup[]): number {
  return unitPrice(line.item, groups, line.selection) * line.quantity;
}

export function cartTotal(lines: readonly CartLine[], groups: MenuGroup[]): number {
  return lines.reduce((sum, line) => sum + lineTotal(line, groups), 0);
}

export function cartCount(lines: readonly CartLine[]): number {
  return lines.reduce((sum, line) => sum + line.quantity, 0);
}

export function modifierNames(line: CartLine, groups: MenuGroup[]): string[] {
  return describePicks(picksFor(line.item, groups, line.selection), groups).map((p) => p.name);
}

/** True when every required modifier group has enough picks and none has too many. */
export function selectionIsValid(item: MenuItem, groups: MenuGroup[], selection: Selection): boolean {
  return problems(item.modifier_group_ids, groups, selection).length === 0;
}

export { visibleGroups, problems };

/**
 * Adds a line, merging into an existing identical one (same item, options, notes and allergy note)
 * up to the per-line quantity cap. Returns the cart unchanged when the line limit is reached.
 */
export function addLine(lines: readonly CartLine[], incoming: CartLine): CartLine[] {
  const same = (l: CartLine) =>
    l.item.id === incoming.item.id &&
    l.notes === incoming.notes &&
    l.allergy === incoming.allergy &&
    JSON.stringify(sortedSelection(l.selection)) === JSON.stringify(sortedSelection(incoming.selection));
  const found = lines.find(same);
  if (found) {
    return lines.map((l) =>
      l.key === found.key ? { ...l, quantity: Math.min(l.quantity + incoming.quantity, MAX_LINE_QUANTITY) } : l,
    );
  }
  if (lines.length >= MAX_CART_LINES) return [...lines];
  return [...lines, { ...incoming, quantity: Math.min(incoming.quantity, MAX_LINE_QUANTITY) }];
}

export function setQuantity(lines: readonly CartLine[], key: string, quantity: number): CartLine[] {
  if (quantity <= 0) return lines.filter((l) => l.key !== key);
  return lines.map((l) => (l.key === key ? { ...l, quantity: Math.min(quantity, MAX_LINE_QUANTITY) } : l));
}

function sortedSelection(selection: Selection): [string, string[]][] {
  return Object.entries(selection)
    .filter(([, ids]) => ids.length > 0)
    .map(([key, ids]): [string, string[]] => [key, [...ids].sort()])
    .sort(([a], [b]) => a.localeCompare(b));
}

/** The request body: ids and choices only, never prices. */
export function toCartRequest(lines: readonly CartLine[], groups: MenuGroup[], clientId: string, note: string): CartIn {
  return {
    client_id: clientId,
    note: note.trim(),
    items: lines.map((line) => ({
      item_id: line.item.id,
      quantity: line.quantity,
      modifiers: picksFor(line.item, groups, line.selection),
      notes: line.notes.trim(),
      allergy: line.allergy.trim(),
    })),
  };
}
