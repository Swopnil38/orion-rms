import type { HouseAccount } from "@/lib/api/house";

/**
 * The most that can be charged to an account right now (POS-04): what the check still owes,
 * capped by the account's available credit. The server enforces the limit; this keeps the
 * screen from offering an amount it would refuse. Null credit (no manager view) means unknown,
 * so only the check's balance caps it.
 */
export function chargeCap(due: number, account: Pick<HouseAccount, "available_credit"> | undefined): number {
  const dueAmount = Math.max(due, 0);
  const available = account?.available_credit?.amount;
  return available === undefined ? dueAmount : Math.min(dueAmount, Math.max(available, 0));
}

/** How much of the credit limit is used, in basis points (0 when there is no limit). */
export function utilizationBp(account: Pick<HouseAccount, "balance" | "credit_limit">): number {
  const limit = account.credit_limit?.amount ?? 0;
  const balance = account.balance?.amount ?? 0;
  if (limit <= 0) return balance > 0 ? 10_000 : 0;
  return Math.min(Math.floor((balance * 10_000) / limit), 10_000);
}

/** A settlement cannot exceed what the account owes. */
export function settlementError(amount: number | null, balance: number): "invalid" | "tooMuch" | null {
  if (amount === null || amount <= 0) return "invalid";
  return amount > balance ? "tooMuch" : null;
}
