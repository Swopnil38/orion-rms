import { describe, expect, it } from "vitest";

import { blankLine, checkEntry, checkLine, groupAccounts, journalTotals, lastMonths, type LineDraft } from "./logic";

const line = (over: Partial<LineDraft>): LineDraft => ({ ...blankLine("k"), ...over });
const A = "11111111-1111-1111-1111-111111111111";
const B = "22222222-2222-2222-2222-222222222222";

describe("checkLine", () => {
  it("ignores an empty row", () => {
    expect(checkLine(blankLine("a"), "USD")).toMatchObject({ blank: true, error: null });
  });
  it("parses money without floats", () => {
    expect(checkLine(line({ accountId: A, debit: "1,234.50" }), "USD")).toMatchObject({ debit: 123450, error: null });
    expect(checkLine(line({ accountId: A, credit: "0.07" }), "USD")).toMatchObject({ credit: 7, error: null });
    expect(checkLine(line({ accountId: A, debit: "100" }), "JPY")).toMatchObject({ debit: 100 });
  });
  it("flags each kind of mistake", () => {
    expect(checkLine(line({ accountId: A, debit: "1.234" }), "USD").error).toBe("amount");
    expect(checkLine(line({ accountId: A, debit: "-5" }), "USD").error).toBe("amount");
    expect(checkLine(line({ debit: "5" }), "USD").error).toBe("account");
    expect(checkLine(line({ accountId: A, debit: "5", credit: "5" }), "USD").error).toBe("bothSides");
    expect(checkLine(line({ accountId: A }), "USD").error).toBe("noAmount");
    expect(checkLine(line({ accountId: A, debit: "0" }), "USD").error).toBe("noAmount");
  });
});

describe("journalTotals", () => {
  it("balances only when both sides match and are above zero", () => {
    const lines = [line({ key: "1", accountId: A, debit: "10.10" }), line({ key: "2", accountId: B, credit: "10.10" })];
    expect(journalTotals(lines, "USD")).toEqual({ debit: 1010, credit: 1010, difference: 0, balanced: true });
    expect(journalTotals([], "USD").balanced).toBe(false);
  });
  it("reports the difference in minor units, even for sums that break floats", () => {
    const lines = [
      line({ key: "1", accountId: A, debit: "0.10" }),
      line({ key: "2", accountId: A, debit: "0.20" }),
      line({ key: "3", accountId: B, credit: "0.30" }),
    ];
    expect(journalTotals(lines, "USD")).toMatchObject({ debit: 30, credit: 30, difference: 0, balanced: true });
    lines[2] = line({ key: "3", accountId: B, credit: "0.29" });
    expect(journalTotals(lines, "USD")).toMatchObject({ difference: 1, balanced: false });
  });
});

describe("checkEntry", () => {
  const valid = {
    entryDate: "2026-10-05",
    memo: " Owner top-up ",
    lines: [
      line({ key: "1", accountId: A, debit: "25" }),
      line({ key: "2", accountId: B, credit: "25", memo: " cash in " }),
      blankLine("3"),
    ],
  };
  it("builds the request body and drops blank rows", () => {
    const result = checkEntry(valid, "USD", "2026-10-06");
    expect(result.errors).toEqual([]);
    expect(result.body).toEqual({
      entry_date: "2026-10-05",
      memo: "Owner top-up",
      lines: [
        { account_id: A, debit: 2500, credit: 0, memo: "" },
        { account_id: B, debit: 0, credit: 2500, memo: "cash in" },
      ],
    });
  });
  it("needs a memo, a real past-or-today date, two lines and a balance", () => {
    expect(checkEntry({ ...valid, memo: " " }, "USD", "2026-10-06").errors).toContain("memo");
    expect(checkEntry({ ...valid, entryDate: "2026-10-07" }, "USD", "2026-10-06").errors).toContain("date");
    expect(checkEntry({ ...valid, entryDate: "" }, "USD", "2026-10-06").errors).toContain("date");
    expect(checkEntry({ ...valid, lines: valid.lines.slice(0, 1) }, "USD", "2026-10-06").errors).toContain(
      "tooFewLines",
    );
    const lopsided = { ...valid, lines: [valid.lines[0], line({ key: "2", accountId: B, credit: "24.99" })] };
    const result = checkEntry(lopsided, "USD", "2026-10-06");
    expect(result.errors).toEqual(["unbalanced"]);
    expect(result.body).toBeNull();
  });
  it("names the line that is wrong", () => {
    const bad = { ...valid, lines: [valid.lines[0], line({ key: "2", credit: "25" })] };
    const result = checkEntry(bad, "USD", "2026-10-06");
    expect(result.lineErrors).toEqual({ "2": "account" });
    expect(result.errors).toContain("lines");
  });
});

describe("groupAccounts", () => {
  it("orders groups as a chart reads and accounts by numeric code", () => {
    const groups = groupAccounts([
      { type: "expense" as const, code: "6100" },
      { type: "asset" as const, code: "1300" },
      { type: "asset" as const, code: "1000" },
      { type: "asset" as const, code: "999" },
    ]);
    expect(groups.map((g) => g.type)).toEqual(["asset", "expense"]);
    expect(groups[0].accounts.map((a) => a.code)).toEqual(["999", "1000", "1300"]);
  });
});

describe("lastMonths", () => {
  it("lists whole months ending with the current one, which ends today", () => {
    expect(lastMonths("2026-02-10", 3)).toEqual([
      { start: "2025-12-01", end: "2025-12-31", month: "2025-12" },
      { start: "2026-01-01", end: "2026-01-31", month: "2026-01" },
      { start: "2026-02-01", end: "2026-02-10", month: "2026-02" },
    ]);
  });
});
