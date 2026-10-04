import type { TableRow, TableWrite } from "@/lib/api/floor";

/** Plan geometry in design units (the API's x/y/width/height). FOH-01. */

export const GRID = 10;
export const MAX_COORD = 4000;
const MARGIN = 40;
const MIN_PLAN = { width: 800, height: 480 };

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}

export function boxOf(table: TableRow): Box {
  return { x: table.x ?? 0, y: table.y ?? 0, width: table.width ?? 80, height: table.height ?? 80 };
}

/** The drawing area: big enough for every table plus a margin. */
export function planBounds(tables: readonly TableRow[]): { width: number; height: number } {
  let width = MIN_PLAN.width;
  let height = MIN_PLAN.height;
  for (const t of tables) {
    const b = boxOf(t);
    width = Math.max(width, b.x + b.width + MARGIN);
    height = Math.max(height, b.y + b.height + MARGIN);
  }
  return { width, height };
}

/** Position and size as percentages of the plan, so the map scales with its container. */
export function percentBox(box: Box, plan: { width: number; height: number }) {
  return {
    left: `${(box.x / plan.width) * 100}%`,
    top: `${(box.y / plan.height) * 100}%`,
    width: `${(box.width / plan.width) * 100}%`,
    height: `${(box.height / plan.height) * 100}%`,
  };
}

export function snap(value: number, grid = GRID): number {
  return Math.round(value / grid) * grid;
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

/** Move a table by a delta, snapped to the grid and kept on the plan. */
export function moveBy<T extends TableRow>(table: T, dx: number, dy: number): T {
  const b = boxOf(table);
  return {
    ...table,
    x: clamp(snap(b.x + dx), 0, MAX_COORD),
    y: clamp(snap(b.y + dy), 0, MAX_COORD),
  };
}

/** Arrow keys move the selected table one grid step (Shift: five steps). */
export function keyDelta(key: string, shift: boolean): [number, number] | null {
  const step = shift ? GRID * 5 : GRID;
  switch (key) {
    case "ArrowLeft":
      return [-step, 0];
    case "ArrowRight":
      return [step, 0];
    case "ArrowUp":
      return [0, -step];
    case "ArrowDown":
      return [0, step];
    default:
      return null;
  }
}

/** Next free numeric table name ("13" after "12"); falls back to "T<n>". */
export function nextTableName(tables: readonly TableRow[]): string {
  const names = new Set(tables.map((t) => t.name));
  const numbers = tables.map((t) => Number(t.name)).filter((n) => Number.isInteger(n) && n > 0);
  let n = numbers.length ? Math.max(...numbers) + 1 : 1;
  while (names.has(String(n))) n += 1;
  return String(n);
}

/** A free spot for a new table: scan the grid left-to-right, top-to-bottom. */
export function freeSpot(tables: readonly TableRow[], size = { width: 80, height: 80 }): { x: number; y: number } {
  const overlaps = (x: number, y: number) =>
    tables.some((t) => {
      const b = boxOf(t);
      return x < b.x + b.width && x + size.width > b.x && y < b.y + b.height && y + size.height > b.y;
    });
  for (let y = MARGIN; y < MAX_COORD; y += size.height + MARGIN) {
    for (let x = MARGIN; x < 1200; x += size.width + MARGIN) {
      if (!overlaps(x, y)) return { x, y };
    }
  }
  return { x: MARGIN, y: MARGIN };
}

/** Editor rows -> the layout write body (only writable fields). Sections that were archived
 * since are dropped so the save does not fail on them. */
export function toLayoutWrite(tables: readonly TableRow[], sectionIds?: ReadonlySet<string>): TableWrite[] {
  return tables.map((t) => ({
    ...(t.id && !t.id.startsWith("new-") ? { id: t.id } : {}),
    section_id: t.section_id && (!sectionIds || sectionIds.has(t.section_id)) ? t.section_id : null,
    name: t.name.trim(),
    shape: t.shape,
    zone: t.zone,
    seats_min: t.seats_min,
    seats_max: t.seats_max,
    x: t.x,
    y: t.y,
    width: t.width,
    height: t.height,
    rotation: t.rotation,
    combinable: t.combinable,
    reservable: t.reservable,
  }));
}

/** Client-side checks that mirror the server's, so mistakes show before saving. */
export function layoutProblems(
  tables: readonly TableRow[],
): { tableKey: string; problem: "name" | "duplicate" | "seats" }[] {
  const seen = new Map<string, number>();
  for (const t of tables) seen.set(t.name.trim(), (seen.get(t.name.trim()) ?? 0) + 1);
  const problems: { tableKey: string; problem: "name" | "duplicate" | "seats" }[] = [];
  for (const t of tables) {
    const key = t.id ?? "";
    const name = t.name.trim();
    if (!name) problems.push({ tableKey: key, problem: "name" });
    else if ((seen.get(name) ?? 0) > 1) problems.push({ tableKey: key, problem: "duplicate" });
    if ((t.seats_min ?? 1) > (t.seats_max ?? 4)) problems.push({ tableKey: key, problem: "seats" });
  }
  return problems;
}
