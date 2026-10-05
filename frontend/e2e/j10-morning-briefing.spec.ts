import { expect, test, type Page } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

/**
 * J-10 Morning briefing with intelligence (R2): the manager opens ORION in the morning, sees what the
 * intelligence layer noticed (a suggested order, the draft week), why, and what each card offers
 * (approve / snooze / dismiss), then the forecast by hour and the prep list behind it. Nothing is
 * approved here: approvals that change data are covered in r2-intelligence.spec.ts.
 * Reads the demo seed, which generates a suggested order and a draft schedule week.
 */

function nav(page: Page, name: string | RegExp) {
  return page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name }).click();
}

test("J-10: the manager reads the morning alerts with their reasons, then the forecast and prep behind them", async ({
  page,
}) => {
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();

  // The alert badge in the navigation says there is something to look at.
  const alertsLink = page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: /^Alerts/ });
  await expect(alertsLink).toContainText(/\d+/);
  await alertsLink.click();
  await expect(page.getByRole("heading", { name: "Alerts", level: 1 })).toBeVisible();
  await expect(page.getByText(/Nothing here changes anything until a person approves it/)).toBeVisible();
  const feed = page.getByRole("list", { name: "Alerts" });

  // ATLAS: a suggested order that says why (forecast usage) and shows its lines and evidence.
  const order = feed.getByRole("article").filter({ hasText: "items from" }).first();
  await expect(order).toBeVisible();
  await expect(order.getByText("Forecast usage over the")).toBeVisible();
  await expect(order.getByRole("table", { name: "Suggested order lines" })).toBeVisible();
  await order.getByText(/^Evidence \(/).click();
  await expect(order.getByText("Produced by", { exact: false })).toBeVisible();

  // Each card offers approve, snooze and dismiss; approving asks first and says it is audited.
  for (const name of ["Approve", "Snooze", "Dismiss"]) {
    await expect(order.getByRole("button", { name })).toBeVisible();
  }
  await order.getByRole("button", { name: "Approve" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/recorded in the audit log/)).toBeVisible();
  await expect(dialog.getByText(/Nothing is sent or published automatically/)).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();

  // VANGUARD: the draft week is a proposal, not a published schedule.
  const draft = feed.getByRole("article").filter({ hasText: "Draft schedule for the week of" }).first();
  await expect(draft).toBeVisible();
  await draft.getByText(/proposed shifts?/).click();
  await expect(draft.getByText(/Nothing is published to staff until you publish the week/)).toBeVisible();

  // Filtering by who raised it narrows the feed to that domain.
  await page.getByLabel("From", { exact: true }).selectOption("vanguard");
  await expect(feed.getByRole("article").filter({ hasText: "items from" })).toHaveCount(0);
  await page.getByLabel("From", { exact: true }).selectOption("");
  await expectAccessible(page);

  // VAULT: flags are framed as a reason to look, never a finding.
  await nav(page, "Vault");
  await expect(page.getByRole("heading", { name: "Vault", level: 1 })).toBeVisible();
  await expect(page.getByText(/A flag is a reason to look, not a finding/)).toBeVisible();
  await expectAccessible(page);

  // ATLAS: expected covers by hour and the generated prep list.
  await nav(page, "Forecast");
  await expect(page.getByRole("heading", { name: "Forecast", level: 1 })).toBeVisible();
  const covers = page.getByText("Expected covers", { exact: true });
  const closed = page.getByText("No forecast for this day yet");
  await expect(covers.or(closed)).toBeVisible();
  // The demo bistro is closed Mondays: step to the next open day.
  if (await closed.isVisible()) await page.getByRole("button", { name: "Next day" }).click();
  await expect(covers).toBeVisible();
  await expect(page.getByRole("table", { name: /Expected covers by hour/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What drives this forecast" })).toBeVisible();
  await page.getByRole("tab", { name: "Prep list" }).click();
  await expect(
    page.getByRole("heading", { name: /^Prep for / }).or(page.getByText("No generated prep list")),
  ).toBeVisible();
  await expectAccessible(page);
});
