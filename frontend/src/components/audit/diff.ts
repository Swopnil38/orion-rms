export interface DiffRow {
  key: string;
  before: string;
  after: string;
  kind: "added" | "removed" | "changed" | "same";
}

const ABSENT = "";

/** A stored value as one line of text: strings as-is, everything else as compact JSON. */
export function displayValue(value: unknown): string {
  if (value === undefined) return ABSENT;
  if (value === null) return "null";
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/**
 * Field-by-field before/after for an audit entry (PLT-05). Objects are compared key by key
 * (sorted, changed first); anything else is shown as a single "value" row.
 */
export function diffEntries(before: unknown, after: unknown): DiffRow[] {
  const b = asRecord(before);
  const a = asRecord(after);
  if ((before != null && !b) || (after != null && !a)) {
    const bs = displayValue(before ?? undefined);
    const as = displayValue(after ?? undefined);
    return [
      { key: "value", before: bs, after: as, kind: bs === as ? "same" : !bs ? "added" : !as ? "removed" : "changed" },
    ];
  }
  const keys = [...new Set([...Object.keys(b ?? {}), ...Object.keys(a ?? {})])].sort();
  const rows = keys.map((key): DiffRow => {
    const inB = b !== null && key in b;
    const inA = a !== null && key in a;
    const bv = inB ? displayValue(b[key]) : ABSENT;
    const av = inA ? displayValue(a[key]) : ABSENT;
    const kind = !inB ? "added" : !inA ? "removed" : bv === av ? "same" : "changed";
    return { key, before: bv, after: av, kind };
  });
  const order = { changed: 0, added: 1, removed: 2, same: 3 } as const;
  return rows.sort((x, y) => order[x.kind] - order[y.kind] || x.key.localeCompare(y.key));
}
