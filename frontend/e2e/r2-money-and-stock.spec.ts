import { expect as baseExpect, test, type Browser, type BrowserContext, type Page } from "@playwright/test";

import { expectAccessible, signIn, signInWithUi } from "./helpers";

// Next compiles pages on first visit in dev; give those first renders room.
const expect = baseExpect.configure({ timeout: 20_000 });

/**
 * R2 money and stock screens: FIN-04 food cost, FIN-05 P&L with expenses, the multi-location overview and org
 * P&L, POS-04 house accounts (desk and pay screen), INV-07 transfers and the owner's MFA reset.
 * Runs against `make seed` data, in order, sharing one registered POS tablet.
 */

const nav = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name, exact: true });

async function gmAtDowntown(page: Page) {
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
}

test.describe("R2 money and stock", () => {
  test("FIN-04: food cost shows theoretical vs actual by ingredient and category, with a CSV", async ({ page }) => {
    await gmAtDowntown(page);
    await nav(page, "Reports").click();
    await expect(page.getByRole("heading", { name: "Reports", level: 1 })).toBeVisible();
    await page.getByRole("tab", { name: "Food cost" }).click();

    const summary = page.getByRole("region", { name: "Food cost summary" });
    await expect(summary.getByText("Theoretical cost")).toBeVisible();
    await expect(summary.getByText("Actual cost")).toBeVisible();
    await expect(summary.getByText("Variance", { exact: true })).toBeVisible();
    await expectAccessible(page);

    // Grouped by category when there is data; either way the toggle works and nothing errors.
    const byCategory = page.getByRole("button", { name: "Category", exact: true });
    if (await byCategory.isVisible()) {
      await byCategory.click();
      await expect(page.getByRole("heading", { name: "By category" })).toBeVisible();
      await page.getByRole("button", { name: "Ingredient", exact: true }).click();
    }

    // Period presets and an invalid range.
    await page.getByRole("button", { name: "Last month" }).click();
    await expect(page.getByRole("button", { name: "Last month" })).toHaveAttribute("aria-pressed", "true");
    await page.getByLabel("From", { exact: true }).fill("2026-12-31");
    await page.getByLabel("To", { exact: true }).fill("2026-12-01");
    await expect(page.getByRole("alert").filter({ hasText: "The end date is before the start date." })).toBeVisible();
    await page.getByRole("button", { name: "This month" }).click();

    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Download CSV" }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^food-cost-\d{4}-\d{2}-\d{2}-\d{4}-\d{2}-\d{2}\.csv$/);
  });

  test("FIN-05: P&L shows prime cost; an expense can be added, edited and voided and the P&L follows", async ({
    page,
  }) => {
    const note = `E2E promo ${Date.now()}`;
    await gmAtDowntown(page);
    await nav(page, "Reports").click();
    await page.getByRole("tab", { name: "P&L" }).click();
    await expect(page.getByTestId("prime-cost")).toBeVisible();
    const pnl = page.getByRole("table", { name: /^Profit and loss from/ });
    await expect(pnl.getByRole("row", { name: /^Prime cost/ })).toBeVisible();
    await expect(pnl.getByRole("row", { name: /^Net operating income/ })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Operating expenses", level: 2 })).toBeVisible();
    await expectAccessible(page);

    const opex = () => pnl.getByRole("row", { name: /^Operating expenses/ }).innerText();
    const before = await opex();

    // Add: validation first, then a real expense for this month.
    await page.getByRole("button", { name: "Add expense" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Add an expense" });
    await dialog.getByRole("button", { name: "Add expense" }).click();
    await expect(dialog.getByText("This is required.")).toBeVisible();
    await dialog.getByLabel("Category").selectOption("marketing");
    await dialog.getByLabel("Amount (USD)").fill("99.50");
    await dialog.getByLabel("Note").fill(note);
    await expectAccessible(page);
    await dialog.getByRole("button", { name: "Add expense" }).click();
    await expect(page.getByText("Expense added", { exact: true })).toBeVisible();
    const row = page.getByRole("row").filter({ hasText: note });
    await expect(row).toBeVisible();
    await expect(row).toContainText("$99.50");
    await expect.poll(opex).not.toBe(before);

    // Edit.
    await row.getByRole("button", { name: /^Edit Marketing/ }).click();
    const edit = page.getByRole("dialog", { name: "Edit expense" });
    await expect(edit.getByLabel("Amount (USD)")).toHaveValue("99.50");
    await edit.getByLabel("Amount (USD)").fill("120.00");
    await edit.getByRole("button", { name: "Save expense" }).click();
    await expect(page.getByText("Expense saved", { exact: true })).toBeVisible();
    await expect(page.getByRole("row").filter({ hasText: note })).toContainText("$120.00");

    // Void: the row leaves, the P&L returns to where it was.
    await page
      .getByRole("row")
      .filter({ hasText: note })
      .getByRole("button", { name: /^Delete Marketing/ })
      .click();
    const confirm = page.getByRole("dialog", { name: "Delete this expense?" });
    await expectAccessible(page);
    await confirm.getByRole("button", { name: "Delete expense" }).click();
    await expect(page.getByText("Expense deleted", { exact: true })).toBeVisible();
    await expect(page.getByRole("row").filter({ hasText: note })).toHaveCount(0);
    await expect.poll(opex).toBe(before);

    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Download CSV" }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^pnl-/);
  });

  test("R2: the all-locations page shows today per location and the org P&L", async ({ page }) => {
    await signIn(page, "gm");
    await page.goto("/locations");
    await page.getByRole("link", { name: /All locations/ }).click();
    await expect(page.getByRole("heading", { name: "All locations", level: 1 })).toBeVisible();
    const today = page.getByRole("table", { name: "Today's numbers at each location" });
    await expect(today.getByRole("link", { name: "Demo Bistro Downtown" })).toBeVisible();
    const pnl = page.getByRole("table", { name: "Profit and loss by location and combined" });
    await expect(pnl.getByRole("columnheader", { name: "Combined" })).toBeVisible();
    await expect(pnl.getByRole("columnheader", { name: "Demo Bistro Downtown" })).toBeVisible();
    await expect(pnl.getByRole("row", { name: /^Prime cost/ })).toBeVisible();
    await expectAccessible(page);
    await today.getByRole("link", { name: "Demo Bistro Downtown" }).click();
    await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  });

  test.describe.serial("POS-04: house accounts", () => {
    let context: BrowserContext;
    let pos: Page;
    let desk: Page;
    const accountName = `E2E Catering ${Date.now().toString().slice(-6)}`;

    async function registerTablet(browser: Browser) {
      const admin = await browser.newContext();
      const page = await admin.newPage();
      await signIn(page, "gm");
      await nav(page, "Devices").click();
      await page.getByRole("button", { name: "Add device" }).first().click();
      await page.getByRole("radio", { name: "POS terminal" }).check();
      await page.getByRole("button", { name: "Create code" }).click();
      const code = (await page.locator(".font-mono.text-display").textContent())?.trim() ?? "";
      expect(code).toMatch(/^[A-Z0-9]{8}$/);
      await admin.close();
      context = await browser.newContext({ viewport: { width: 1180, height: 820 } });
      pos = await context.newPage();
      await pos.goto("/pos");
      await pos.getByLabel("Registration code").fill(code);
      await pos.getByLabel("Device name").fill("E2E house POS");
      await pos.getByRole("button", { name: "Register tablet" }).click();
      await expect(pos.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
    }

    const pin = async (scope: Page | ReturnType<Page["getByRole"]>, digits: string) => {
      for (const d of digits) await scope.getByRole("button", { name: `Digit ${d}` }).click();
    };

    test.beforeAll(async ({ browser }) => {
      await registerTablet(browser);
      const deskContext = await browser.newContext();
      desk = await deskContext.newPage();
      await signIn(desk, "gm");
    });

    test.afterAll(async () => {
      await context.close();
      await desk.context().close();
    });

    test("a manager creates an account with a small credit limit", async () => {
      await nav(desk, "House accounts").click();
      await expect(desk.getByRole("heading", { name: "House accounts", level: 1 })).toBeVisible();
      await expect(desk.getByRole("link", { name: "Harbor Realty" })).toBeVisible();
      await expectAccessible(desk);

      await desk.getByRole("button", { name: "New account" }).first().click();
      const dialog = desk.getByRole("dialog", { name: "New house account" });
      await dialog.getByRole("button", { name: "Create account" }).click();
      await expect(dialog.getByText("Enter a name.")).toBeVisible();
      await dialog.getByLabel("Name").fill(accountName);
      await dialog.getByLabel("Credit limit (USD)").fill("2.00");
      await dialog.getByLabel("Contact").fill("Pat Planner");
      await expectAccessible(desk);
      await dialog.getByRole("button", { name: "Create account" }).click();
      await expect(desk.getByText(`${accountName} saved`, { exact: true })).toBeVisible();
      const row = desk.getByRole("row").filter({ hasText: accountName });
      await expect(row).toContainText("$2.00");
      await expect(row).toContainText("Active");
    });

    test("the POS refuses a charge over the limit, then charges once the limit is raised", async () => {
      test.setTimeout(90_000);
      await expect(pos.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
      await pin(pos, "5000");
      await expect(pos.getByRole("heading", { name: "Tables", level: 1 })).toBeVisible();
      await pos.getByRole("button", { name: /^Table P4,/ }).click();
      const seatDialog = pos.getByRole("dialog", { name: "Table P4" });
      await seatDialog.getByRole("button", { name: "Seat and start order" }).click();
      const panel = pos.getByRole("complementary", { name: /^Check for/ });
      await expect(panel.getByRole("heading", { name: "Table P4" })).toBeVisible();
      await pos.getByRole("navigation", { name: "Menu categories" }).getByRole("button", { name: "Drinks" }).click();
      await pos
        .getByRole("region", { name: "Menu items" })
        .getByRole("button", { name: /^Espresso/ })
        .click();
      await panel.getByRole("button", { name: /^Send 1 item/ }).click();
      await expect(pos.getByText(/changes? syncing/)).toHaveCount(0);
      await panel.getByRole("button", { name: "Pay" }).click();
      await expect(pos.getByRole("heading", { name: "Payment", level: 2 })).toBeVisible();

      await pos.getByRole("radio", { name: "House account" }).click();
      await pos.getByLabel("Account").selectOption({ label: accountName });
      await expectAccessible(pos);
      await pos.getByRole("button", { name: /^Charge .* to account$/ }).click();

      // A server cannot charge accounts on their own: a manager approves, then the limit refuses.
      const approval = pos.getByRole("dialog", { name: "Manager approval" });
      await expect(approval).toBeVisible();
      await expect(approval.getByText(new RegExp(`^Charge .* to ${accountName}$`))).toBeVisible();
      await pin(approval, "3000");
      await expect(pos.getByText("That is over the account's credit limit.", { exact: true })).toBeVisible();
      await expect(pos.getByText("Paid in full")).toHaveCount(0);

      // A manager raises the limit at the desk.
      await nav(desk, "House accounts").click();
      await desk
        .getByRole("row")
        .filter({ hasText: accountName })
        .getByRole("button", { name: `Edit ${accountName}` })
        .click();
      const edit = desk.getByRole("dialog", { name: "Edit account" });
      await edit.getByLabel("Credit limit (USD)").fill("500.00");
      await edit.getByRole("button", { name: "Save account" }).click();
      await expect(desk.getByText(`${accountName} saved`, { exact: true })).toBeVisible();

      await pos.getByRole("button", { name: /^Charge .* to account$/ }).click();
      const approval2 = pos.getByRole("dialog", { name: "Manager approval" });
      await expect(approval2).toBeVisible();
      await pin(approval2, "3000");
      await expect(pos.getByText(/charged to /).first()).toBeVisible();
      await expect(pos.getByText("Paid in full")).toBeVisible();
      await expect(pos.getByRole("listitem").filter({ hasText: "House account" }).first()).toBeVisible();
      await pos.getByRole("button", { name: "Close check" }).click();
    });

    test("the statement shows the charge; recording a payment lowers the balance and cannot overpay", async () => {
      await nav(desk, "House accounts").click();
      await desk.getByRole("link", { name: accountName }).click();
      await expect(desk.getByRole("heading", { name: accountName, level: 1 })).toBeVisible();
      const entries = desk.getByRole("table", { name: /^Account activity from/ });
      const charge = entries.getByRole("row").filter({ hasText: "Charge" });
      await expect(charge).toContainText(/Check #\d+/);
      const summary = desk.getByRole("region", { name: "Statement summary" });
      await expect(summary).toContainText("$3.81");
      await expectAccessible(desk);

      await desk.getByRole("button", { name: "Record payment" }).click();
      const dialog = desk.getByRole("dialog", { name: `Record a payment from ${accountName}` });
      await dialog.getByLabel("Amount (USD)").fill("999.00");
      await dialog.getByRole("button", { name: "Record payment" }).click();
      await expect(dialog.getByText(/^That is more than the account owes/)).toBeVisible();
      await dialog.getByLabel("Amount (USD)").fill("1.00");
      await dialog.getByLabel("Paid by").selectOption("check");
      await dialog.getByLabel("Reference").fill("E2E-1001");
      await dialog.getByRole("button", { name: "Record payment" }).click();
      await expect(desk.getByText(`Payment from ${accountName} recorded`, { exact: true })).toBeVisible();
      const payment = entries.getByRole("row").filter({ hasText: "Payment" });
      await expect(payment).toContainText("Check · E2E-1001");
      await expect(summary.getByText("Closing balance").locator("..")).toContainText("$2.81");
    });
  });

  test.describe.serial("INV-07: transfers", () => {
    test("a manager drafts, edits, sends and cancels transfers to the commissary", async ({ page }) => {
      await gmAtDowntown(page);
      await nav(page, "Inventory").click();
      await page.getByRole("link", { name: "Transfers", exact: true }).click();
      await expect(page.getByRole("heading", { name: "Transfers", level: 2 })).toBeVisible();
      await expectAccessible(page);

      // Draft a transfer: validation, then butter to the central kitchen.
      await page.getByRole("button", { name: "New transfer" }).first().click();
      const form = page.getByRole("dialog", { name: "New transfer" });
      await form.getByRole("button", { name: "Create draft" }).click();
      await expect(form.getByRole("alert").filter({ hasText: "Choose where to send it." })).toBeVisible();
      await form.getByLabel("To", { exact: true }).selectOption({ label: "Demo Central Kitchen (Commissary)" });
      const ingredient = form.getByLabel("Ingredient");
      const butter = await ingredient.locator("option", { hasText: /^Butter \(/ }).getAttribute("value");
      await ingredient.selectOption(butter ?? "");
      await form.getByLabel(/^Quantity/).fill("1");
      await form.getByLabel("Notes").fill("E2E transfer");
      await expectAccessible(page);
      await form.getByRole("button", { name: "Create draft" }).click();
      await expect(page.getByText(/^Draft transfer #\d+ created$/)).toBeVisible();

      // The detail opens on the draft: edit the quantity, then send.
      const detail = page.getByRole("dialog", { name: /^Transfer #\d+$/ });
      await expect(detail.getByText("Draft", { exact: true })).toBeVisible();
      await detail.getByRole("button", { name: "Edit draft" }).click();
      const editForm = page.getByRole("dialog", { name: /^Edit transfer #\d+$/ });
      await editForm.getByLabel(/^Quantity/).fill("2");
      await editForm.getByRole("button", { name: "Save draft" }).click();
      await expect(page.getByText("Draft saved", { exact: true })).toBeVisible();
      await expect(detail.getByRole("row", { name: /Butter/ })).toContainText("2");
      await detail.getByRole("button", { name: "Send transfer" }).click();
      const confirm = page.getByRole("dialog", { name: /^Send transfer #\d+\?$/ });
      await expectAccessible(page);
      await confirm.getByRole("button", { name: "Send transfer" }).click();
      await expect(page.getByText(/^Transfer #\d+ sent$/)).toBeVisible();
      await expect(detail.getByText("On its way", { exact: true })).toBeVisible();
      await detail.getByRole("button", { name: "Close" }).last().click();
      await expect(
        page.getByRole("row").filter({ hasText: "Demo Central Kitchen" }).filter({ hasText: "On its way" }),
      ).toBeVisible();

      // A second draft is cancelled before it moves anything.
      await page.getByRole("button", { name: "New transfer" }).first().click();
      const second = page.getByRole("dialog", { name: "New transfer" });
      await second.getByLabel("To", { exact: true }).selectOption({ label: "Demo Central Kitchen (Commissary)" });
      await second.getByLabel("Ingredient").selectOption(butter ?? "");
      await second.getByLabel(/^Quantity/).fill("1");
      await second.getByRole("button", { name: "Create draft" }).click();
      const draftDetail = page.getByRole("dialog", { name: /^Transfer #\d+$/ });
      await draftDetail.getByRole("button", { name: "Cancel transfer" }).click();
      await page
        .getByRole("dialog", { name: /^Cancel transfer #\d+\?$/ })
        .getByRole("button", { name: "Cancel transfer" })
        .click();
      await expect(page.getByText(/^Transfer #\d+ cancelled$/)).toBeVisible();
    });

    test("the owner checks in the delivery at the commissary with a shortfall", async ({ browser }) => {
      const context = await browser.newContext();
      const page = await context.newPage();
      await signInWithUi(page, "owner");
      await page.goto("/locations");
      await page.getByRole("link", { name: /Demo Central Kitchen/ }).click();
      await page.waitForURL(/\/m\/[0-9a-f-]+/);
      await nav(page, "Inventory").click();
      await page.getByRole("link", { name: "Transfers", exact: true }).click();
      await expect(page.getByText("This location is a commissary.", { exact: false })).toBeVisible();
      await page.getByRole("tab", { name: /^Incoming/ }).click();
      const row = page.getByRole("row").filter({ hasText: "Demo Bistro Downtown" }).filter({ hasText: "On its way" });
      await expect(row).toHaveCount(1);
      await row.getByRole("button", { name: /^Transfer #\d+$/ }).click();
      const detail = page.getByRole("dialog", { name: /^Transfer #\d+$/ });
      await detail.getByRole("button", { name: "Check in delivery" }).click();
      await expectAccessible(page);

      // Every line needs a quantity; 1.5 of the 2 sent is a shortfall of 0.5.
      const qty = detail.getByLabel(/^Received/);
      await qty.fill("");
      await expect(detail.getByRole("button", { name: "Confirm received" })).toBeDisabled();
      await qty.fill("1.5");
      await expect(detail.getByText("Short by 0.5")).toBeVisible();
      await expect(detail.getByRole("status").filter({ hasText: "1 line differs from what was sent." })).toBeVisible();
      await detail.getByRole("button", { name: "Confirm received" }).click();
      await expect(page.getByText("Received with 1 difference", { exact: true })).toBeVisible();
      await expect(
        page.getByRole("row").filter({ hasText: "Demo Bistro Downtown" }).filter({ hasText: "Differences" }),
      ).toBeVisible();

      await page
        .getByRole("row")
        .filter({ hasText: "Differences" })
        .getByRole("button", { name: /^Transfer #\d+$/ })
        .click();
      const done = page.getByRole("dialog", { name: /^Transfer #\d+$/ });
      await expect(done.getByRole("row", { name: /Butter/ })).toContainText("Short");
      await context.close();
    });
  });

  test("PLT-02: an owner resets someone's two-step sign-in; they enrol again; nobody resets themselves", async ({
    browser,
  }) => {
    const context = await browser.newContext();
    const page = await context.newPage();
    await signInWithUi(page, "owner");
    await nav(page, "Team").click();
    await expect(page.getByRole("heading", { name: "Team", level: 1 })).toBeVisible();

    // Not enrolled: the server says so in plain words and the dialog stays open.
    await page.getByRole("button", { name: "Sofia Server" }).click();
    const sheet = page.getByRole("dialog", { name: "Sofia Server" });
    await sheet.getByRole("button", { name: "Reset two-step sign-in" }).click();
    const confirm = page.getByRole("dialog", { name: "Reset two-step sign-in for Sofia Server?" });
    await expectAccessible(page);
    await confirm.getByRole("button", { name: "Reset two-step sign-in" }).click();
    await expect(confirm.getByRole("alert")).toContainText("has not set up two-step sign-in");
    await confirm.getByRole("button", { name: "Cancel" }).click();
    await page.keyboard.press("Escape");

    // Yourself: disabled.
    await page.getByRole("button", { name: "Olivia Owner" }).click();
    await expect(
      page.getByRole("dialog", { name: "Olivia Owner" }).getByRole("button", { name: "Reset two-step sign-in" }),
    ).toBeDisabled();
    await page.keyboard.press("Escape");

    // The general manager is enrolled: the reset works, and they set it up again at next sign-in.
    await page.getByRole("button", { name: "Gabe Manager" }).click();
    await page
      .getByRole("dialog", { name: "Gabe Manager" })
      .getByRole("button", { name: "Reset two-step sign-in" })
      .click();
    await page
      .getByRole("dialog", { name: "Reset two-step sign-in for Gabe Manager?" })
      .getByRole("button", { name: "Reset two-step sign-in" })
      .click();
    await expect(page.getByText("Two-step sign-in reset for Gabe Manager", { exact: true })).toBeVisible();
    await context.close();

    const again = await browser.newContext();
    const gmPage = await again.newPage();
    // signInWithUi enrols when the server asks for set-up and records the new secret for later specs.
    await signInWithUi(gmPage, "gm");
    await expect(gmPage.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
    await again.close();
  });
});
