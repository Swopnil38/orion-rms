import { expect, test, type Page } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

const nav = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name, exact: true });
const section = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Accounting sections" }).getByRole("link", { name, exact: true });

/** Fills the new-entry form with one debit and one credit line. */
async function fillEntry(page: Page, memo: string, debit: string, credit: string, date?: string) {
  if (date) await page.getByLabel("Entry date").fill(date);
  await page.getByLabel("Memo", { exact: true }).fill(memo);
  await page.getByLabel("Account for line 1").selectOption({ label: "1000 · Cash" });
  await page.getByLabel("Debit for line 1").fill(debit);
  await page.getByLabel("Account for line 2").selectOption({ label: "3000 · Owner equity" });
  await page.getByLabel("Credit for line 2").fill(credit);
}

/**
 * FIN-06: the in-house books. A GM reads the seeded chart, posts a balanced manual entry, finds it in the
 * journal and the trial balance, and reverses it. The owner then locks a period and is refused a posting
 * dated inside it. The save button stays disabled until debits equal credits.
 */
test("FIN-06: chart, manual entry, trial balance, reversal, period lock", async ({ page, browser }) => {
  test.setTimeout(180_000);
  await signIn(page, "gm");
  await nav(page, "Accounting").click();
  await expect(page.getByRole("heading", { name: "Accounting", level: 1 })).toBeVisible();
  await expect(page.getByText("Cash position", { exact: true })).toBeVisible();
  await expect(page.getByTestId("period-status")).toBeVisible();
  await expectAccessible(page);
  // Both themes pass contrast.
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "dark"));
  await expectAccessible(page);
  await page.evaluate(() => document.documentElement.setAttribute("data-theme", "light"));

  // The seeded chart is grouped by type; only the owner may change it.
  await section(page, "Chart of accounts").click();
  await expect(page.getByRole("heading", { name: "Assets", level: 2 })).toBeVisible();
  const assets = page.getByRole("region", { name: "Assets" });
  await expect(assets.getByRole("cell", { name: "1000", exact: true })).toBeVisible();
  await expect(assets.getByRole("cell", { name: "Cash", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add account" })).toHaveCount(0);
  await expectAccessible(page);

  // A manual entry: Save waits for a balance.
  await section(page, "Journal").click();
  await page.getByRole("link", { name: "New journal entry" }).click();
  await expect(page.getByRole("heading", { name: "New journal entry", level: 2 })).toBeVisible();
  const save = page.getByRole("button", { name: "Post entry" });
  await expect(save).toBeDisabled();
  await fillEntry(page, "E2E owner top-up", "125.00", "100.00");
  await expect(page.getByText("Out of balance by $25.00")).toBeVisible();
  await expect(save).toBeDisabled();
  await page.getByLabel("Credit for line 2").fill("125.00");
  await expect(page.getByText("Balanced", { exact: true })).toBeVisible();
  await expect(page.getByTestId("total-debit")).toHaveText("$125.00");
  await expect(page.getByTestId("total-credit")).toHaveText("$125.00");
  await expect(save).toBeEnabled();
  await page.setViewportSize({ width: 1024, height: 900 });
  await expectAccessible(page);
  await save.click();

  // It opens in the journal with its lines.
  const detail = page.getByTestId("entry-detail");
  await expect(detail).toBeVisible();
  await expect(detail.getByText("E2E owner top-up")).toBeVisible();
  await expect(detail.getByRole("cell", { name: /1000\s+Cash/ })).toBeVisible();
  await expectAccessible(page);
  await page.keyboard.press("Escape");
  const journal = page.getByRole("table", { name: "Journal" });
  await expect(journal.getByRole("button", { name: "E2E owner top-up" }).first()).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 1000 });
  await expectAccessible(page);

  // And in the trial balance, which still balances.
  await section(page, "Reports").click();
  await page.getByRole("tab", { name: "Trial balance" }).click();
  const trial = page.getByRole("table", { name: /Trial balance as of/ });
  await expect(trial.getByRole("row", { name: /Owner equity/ })).toContainText("$125.00");
  await expect(page.getByText("Balanced", { exact: true })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("tab", { name: "Profit & loss" }).click();
  await expect(page.getByRole("cell", { name: "Net income" }).first()).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("tab", { name: "Balance sheet" }).click();
  await expect(page.getByText("Balanced", { exact: true })).toBeVisible();
  await page.getByRole("tab", { name: "General ledger" }).click();
  await page.getByLabel("Account", { exact: true }).selectOption({ label: "3000 · Owner equity" });
  await expect(page.getByRole("table", { name: /General ledger for 3000/ })).toContainText("E2E owner top-up");
  await expectAccessible(page);

  // Reverse it: both the original and the reversal show, the original marked.
  await section(page, "Journal").click();
  await journal.getByRole("button", { name: "E2E owner top-up" }).first().click();
  await detail.getByRole("button", { name: "Reverse entry" }).click();
  const dialog = page.getByRole("dialog", { name: "Reverse this entry?" });
  const confirm = dialog.getByRole("button", { name: "Reverse entry" });
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel("Why is it reversed?").fill("Entered by mistake");
  await expectAccessible(page);
  await confirm.click();
  await expect(page.getByText("Entry reversed", { exact: true })).toBeVisible();
  // The sheet now shows the reversal, which points back at the original.
  await expect(detail).toContainText("Entered by mistake");
  await expect(detail.getByRole("button", { name: "Open the original" })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("dialog", { name: "Journal entry" }).getByRole("button", { name: "Close" }).click();
  await expect(detail).toBeHidden();
  const original = page.getByRole("row", { name: /E2E owner top-up/ }).first();
  await expect(original).toContainText("Reversed");
  await expect(page.getByRole("button", { name: /Reversal of .*Entered by mistake/ }).first()).toBeVisible();
  await expectAccessible(page);

  // The GM cannot move the period lock; the owner can, and a posting inside it is refused.
  await nav(page, "Accounting").click();
  await expect(page.getByRole("button", { name: "Manage lock" })).toHaveCount(0);

  const ownerContext = await browser.newContext();
  const owner = await ownerContext.newPage();
  await signIn(owner, "owner");
  await nav(owner, "Accounting").click();
  await owner.getByRole("button", { name: "Manage lock" }).click();
  const lockDialog = owner.getByRole("dialog", { name: "Period lock" });
  const through = await lockDialog.getByLabel("Lock the books through").inputValue();
  expect(through).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  await lockDialog.getByRole("button", { name: "Lock books" }).click();
  await expect(lockDialog).toContainText("Books are locked through");
  await expectAccessible(owner);
  await lockDialog.getByRole("button", { name: "Close", exact: true }).first().click();
  await expect(owner.getByTestId("period-status")).toContainText("Locked");

  await owner.goto(owner.url().replace(/\/accounting.*$/, "/accounting/journal/new"));
  await fillEntry(owner, "E2E inside the lock", "10.00", "10.00", through);
  await owner.getByRole("button", { name: "Post entry" }).click();
  await expect(owner.getByRole("alert").filter({ hasText: "locked" })).toBeVisible();
  await expectAccessible(owner);

  // Reopen so the books are left as they were found.
  await nav(owner, "Accounting").click();
  await owner.getByRole("button", { name: "Manage lock" }).click();
  await owner.getByRole("dialog", { name: "Period lock" }).getByRole("button", { name: "Unlock all" }).click();
  await owner
    .getByRole("dialog", { name: "Period lock" })
    .getByRole("button", { name: "Close", exact: true })
    .first()
    .click();
  await expect(owner.getByTestId("period-status")).toContainText("No period is locked");
  await ownerContext.close();
});
