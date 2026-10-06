import { parseMoneyInput } from "@/components/staff/money-input";
import { addDays } from "@/components/staff/time";
import type { LedgerAccountType, LedgerManualEntry } from "@/lib/api/ledger";

/** One editable line of a journal entry; amounts are what the person typed. */
export interface LineDraft {
  key: string;
  accountId: string;
  debit: string;
  credit: string;
  memo: string;
}

export type LineError = "account" | "amount" | "bothSides" | "noAmount";

export interface LineCheck {
  debit: number;
  credit: number;
  /** A line with nothing in it is ignored, so a form can start with spare rows. */
  blank: boolean;
  error: LineError | null;
}

export function blankLine(key: string): LineDraft {
  return { key, accountId: "", debit: "", credit: "", memo: "" };
}

function amount(text: string, currency: string): number | null {
  if (text.trim() === "") return 0;
  return parseMoneyInput(text, currency);
}

/** Checks one line without floats. A typed amount that is not a plain number is "amount". */
export function checkLine(line: LineDraft, currency: string): LineCheck {
  const debit = amount(line.debit, currency);
  const credit = amount(line.credit, currency);
  const blank = line.accountId === "" && line.debit.trim() === "" && line.credit.trim() === "";
  if (blank) return { debit: 0, credit: 0, blank, error: null };
  if (debit === null || credit === null) return { debit: debit ?? 0, credit: credit ?? 0, blank, error: "amount" };
  if (line.accountId === "") return { debit, credit, blank, error: "account" };
  if (debit > 0 && credit > 0) return { debit, credit, blank, error: "bothSides" };
  if (debit === 0 && credit === 0) return { debit, credit, blank, error: "noAmount" };
  return { debit, credit, blank, error: null };
}

export interface Totals {
  debit: number;
  credit: number;
  /** Debits minus credits; the entry balances when this is 0. */
  difference: number;
  balanced: boolean;
}

/** Live totals of every line that parses; the entry is balanced when both sides match and are above zero. */
export function journalTotals(lines: readonly LineDraft[], currency: string): Totals {
  let debit = 0;
  let credit = 0;
  for (const line of lines) {
    const check = checkLine(line, currency);
    debit += check.debit;
    credit += check.credit;
  }
  return { debit, credit, difference: debit - credit, balanced: debit === credit && debit > 0 };
}

export type EntryError = "memo" | "date" | "tooFewLines" | "unbalanced" | "lines";

export interface EntryDraft {
  entryDate: string;
  memo: string;
  lines: readonly LineDraft[];
}

export interface EntryCheck {
  errors: EntryError[];
  lineErrors: Record<string, LineError>;
  totals: Totals;
  /** The request body when the draft is valid. */
  body: LedgerManualEntry | null;
}

/** Everything the form needs: why Save is disabled, per-line errors, totals and the request body. */
export function checkEntry(draft: EntryDraft, currency: string, today: string): EntryCheck {
  const errors: EntryError[] = [];
  const lineErrors: Record<string, LineError> = {};
  const used: { line: LineDraft; check: LineCheck }[] = [];
  for (const line of draft.lines) {
    const check = checkLine(line, currency);
    if (check.blank) continue;
    if (check.error) lineErrors[line.key] = check.error;
    used.push({ line, check });
  }
  const totals = journalTotals(draft.lines, currency);
  if (draft.memo.trim() === "") errors.push("memo");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(draft.entryDate) || draft.entryDate > today) errors.push("date");
  if (Object.keys(lineErrors).length > 0) errors.push("lines");
  if (used.length < 2) errors.push("tooFewLines");
  if (used.length >= 2 && !totals.balanced) errors.push("unbalanced");
  if (errors.length > 0) return { errors, lineErrors, totals, body: null };
  return {
    errors,
    lineErrors,
    totals,
    body: {
      entry_date: draft.entryDate,
      memo: draft.memo.trim(),
      lines: used.map(({ line, check }) => ({
        account_id: line.accountId,
        debit: check.debit,
        credit: check.credit,
        memo: line.memo.trim(),
      })),
    },
  };
}

/** Account types in the order a chart is read. */
export const TYPE_ORDER: readonly LedgerAccountType[] = ["asset", "liability", "equity", "revenue", "expense"];

/** Groups accounts by type, sorted by code within each group. Empty groups are dropped. */
export function groupAccounts<T extends { type: LedgerAccountType; code: string }>(
  accounts: readonly T[],
): { type: LedgerAccountType; accounts: T[] }[] {
  return TYPE_ORDER.map((type) => ({
    type,
    accounts: accounts
      .filter((a) => a.type === type)
      .sort((a, b) => a.code.localeCompare(b.code, "en", { numeric: true })),
  })).filter((group) => group.accounts.length > 0);
}

/** The last day of each of the ``count`` months ending with the month of ``today``, oldest first. */
export function lastMonths(today: string, count: number): { start: string; end: string; month: string }[] {
  const out: { start: string; end: string; month: string }[] = [];
  let cursor = `${today.slice(0, 7)}-01`;
  for (let i = 0; i < count; i += 1) {
    const [y, m] = cursor.split("-").map(Number);
    const next = m === 12 ? `${y + 1}-01-01` : `${y}-${String(m + 1).padStart(2, "0")}-01`;
    const last = addDays(next, -1);
    out.unshift({ start: cursor, end: last > today ? today : last, month: cursor.slice(0, 7) });
    cursor = `${addDays(cursor, -1).slice(0, 7)}-01`;
  }
  return out;
}

/** The day before ``today``: the latest day a lock or a "post day" can name. */
export function yesterday(today: string): string {
  return addDays(today, -1);
}
