import { expect, test } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

/** Opens the Demo Bistro Downtown desk and returns its base path (/m/<id>). */
async function openDesk(page: import("@playwright/test").Page) {
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  const match = /\/m\/([^/]+)/.exec(page.url());
  expect(match).not.toBeNull();
  return `/m/${match![1]}`;
}

/**
 * J-07: receiving and counting stock (INV-04, INV-02, INV-05). A manager orders Ribeye, receives it at a
 * higher price than ordered, counts the walk-in, approves the variance and sees both movements in the ledger.
 */
test("J-07: order, receive with a price change, count, approve variance, see the ledger", async ({ page }) => {
  const base = await openDesk(page);

  await page.goto(`${base}/inventory/purchase-orders`);
  await expect(page.getByRole("heading", { name: "Inventory" })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("link", { name: "New purchase order" }).first().click();

  await page.getByLabel("Ingredient for line 1").selectOption({ label: "Ribeye" });
  await page.getByLabel("Quantity for line 1").fill("2");
  await expectAccessible(page);
  await page.getByRole("button", { name: "Create purchase order" }).click();

  await expect(page.getByRole("button", { name: "Send to supplier" })).toBeVisible();
  await page.getByRole("button", { name: "Send to supplier" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Send to supplier" }).click();
  await expect(page.getByRole("button", { name: "Receive delivery" })).toBeVisible();

  await page.getByRole("button", { name: "Receive delivery" }).click();
  await page.getByLabel("Unit price charged for Ribeye").fill("123.45");
  await expect(page.getByText(/Price change\. Ordered at/)).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Confirm receipt" }).click();
  await expect(page.getByText(/Received/).first()).toBeVisible();

  // Count the walk-in and record fewer Ribeye than expected.
  await page.goto(`${base}/inventory/counts`);
  await page.getByRole("button", { name: "Start count" }).first().click();
  await page.getByRole("dialog").getByLabel("Storage zone").selectOption({ label: "Walk-in" });
  await page.getByRole("dialog").getByRole("button", { name: "Start count" }).click();
  await page.getByLabel("Counted quantity of Ribeye").fill("5000");
  await page.getByRole("button", { name: "Save counts" }).click();
  await page.getByRole("button", { name: "Submit for approval" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Submit count" }).click();
  await expect(page.getByRole("heading", { name: "Variance" })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Approve count" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Approve count" }).click();
  await expect(page.getByText(/Count approved|approved/i).first()).toBeVisible();

  // The ledger shows the receipt and the count adjustment.
  await page.goto(`${base}/inventory`);
  await page.getByRole("link", { name: "Ribeye" }).first().click();
  const ledger = page.getByRole("table", { name: /Stock ledger/ });
  await expect(ledger.getByText("Received").first()).toBeVisible();
  await expect(ledger.getByText("Count adjustment").first()).toBeVisible();
  await expectAccessible(page);
});

/** MNU-01/03/05: create an item with a modifier group, then 86 it from the item list. */
test("menu: create an item with a modifier and 86 it", async ({ page }) => {
  const base = await openDesk(page);
  const stamp = Date.now().toString().slice(-6);
  const group = `Doneness ${stamp}`;
  const item = `Test steak ${stamp}`;

  await page.goto(`${base}/menu/modifiers`);
  await expectAccessible(page);
  await page.getByRole("button", { name: "New modifier group" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill(group);
  await dialog.getByLabel("Minimum choices").fill("1");
  await dialog.getByLabel("Maximum choices").fill("1");
  await dialog.getByRole("button", { name: "Add option" }).click();
  await dialog.getByLabel("Name of option 1").fill("Rare");
  await dialog.getByRole("button", { name: "Add option" }).click();
  await dialog.getByLabel("Name of option 2").fill("Well done");
  await dialog.getByRole("button", { name: "Create group" }).click();
  await expect(page.getByText(`${group} saved.`, { exact: true })).toBeVisible();

  await page.goto(`${base}/menu`);
  await page.getByRole("link", { name: "New item" }).first().click();
  await page.getByLabel("Name", { exact: true }).fill(item);
  await page.getByLabel("Category", { exact: true }).selectOption({ index: 1 });
  await page.getByLabel("Base price").fill("31.50");
  await page.getByRole("checkbox", { name: group }).check();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Create item" }).click();
  await expect(page.getByText(`${item} saved.`, { exact: true })).toBeVisible();

  await page.goto(`${base}/menu`);
  await page.getByRole("button", { name: `86 ${item}` }).click();
  await expect(page.getByText(`${item} is 86'd.`, { exact: false }).first()).toBeVisible();
  await page.goto(`${base}/menu/eighty-six`);
  await expect(page.getByRole("cell", { name: item, exact: true })).toBeVisible();
  await expectAccessible(page);
});
