import { expect as baseExpect, test, type BrowserContext, type Page } from "@playwright/test";

import { expectAccessible, signIn, signInWithUi } from "./helpers";

// Next compiles pages on first visit in dev; give those first renders room.
const expect = baseExpect.configure({ timeout: 20_000 });

/**
 * R4 desk screens: INT-10 API keys and webhooks, FIN-06 accounting setup, account mapping and
 * reconciliation, INT-07 delivery store mapping and the failure queue, INT-09 Reserve with Google.
 * Runs against `make seed` data (fake adapters: nothing leaves the machine).
 */

const nav = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name, exact: true });
const tab = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Integration sections" }).getByRole("link", { name, exact: true });

async function ownerAtIntegrations(page: Page) {
  await nav(page, "Integrations").click();
  await expect(page.getByRole("heading", { name: "Integrations", level: 1 })).toBeVisible();
}

test.describe("R4 integrations", () => {
  // The owner signs in once (two-step verification waits for a fresh code each time) and the
  // journeys below share that session, in order.
  test.describe.configure({ mode: "serial" });
  let context: BrowserContext;
  let page: Page;

  test.beforeAll(async ({ browser }) => {
    context = await browser.newContext();
    page = await context.newPage();
    await signInWithUi(page, "owner");
  });

  test.afterAll(async () => {
    await context.close();
  });

  test("INT-10: the owner issues an API key shown once, adds a webhook endpoint, tests it and revokes the key", async () => {
    const keyName = `E2E key ${Date.now()}`;
    await ownerAtIntegrations(page);

    // The entry lands on the first screen the owner may open.
    await expect(page).toHaveURL(/\/integrations\/api$/);
    await expect(page.getByRole("heading", { name: "Public API keys", level: 2 })).toBeVisible();
    await expect(
      page
        .getByRole("table", { name: "Public API keys" })
        .getByRole("cell", { name: "Demo reporting key", exact: true }),
    ).toBeVisible();
    await expectAccessible(page);

    // Validation first, then a real key.
    await page.getByRole("button", { name: "New API key" }).first().click();
    const sheet = page.getByRole("dialog", { name: "New API key" });
    await sheet.getByRole("button", { name: "Create key" }).click();
    await expect(sheet.getByText("Enter a name.")).toBeVisible();
    await expect(sheet.getByText("Pick at least one thing the key may read.")).toBeVisible();
    await sheet.getByLabel("Name").fill(keyName);
    await sheet.getByRole("checkbox", { name: "Menu" }).check();
    await sheet.getByLabel("Requests per minute").fill("0");
    await sheet.getByRole("button", { name: "Create key" }).click();
    await expect(sheet.getByText("Use a whole number from 1 to 6000.")).toBeVisible();
    await sheet.getByLabel("Requests per minute").fill("30");
    await sheet.getByRole("button", { name: "Create key" }).click();

    // The plaintext appears once, in a dialog that must be closed on purpose.
    const issued = page.getByRole("dialog", { name: "Your new API key" });
    const plaintext = await issued.getByLabel("API key").inputValue();
    expect(plaintext).toMatch(/^ok_[0-9a-f]{8}_/);
    await expectAccessible(page);
    await page.keyboard.press("Escape");
    await expect(issued).toBeVisible();
    await issued.getByRole("button", { name: "I have saved it" }).click();
    await expect(issued).toBeHidden();

    // From now on only the prefix is shown, even after a reload.
    const row = page.getByRole("row", { name: new RegExp(keyName) });
    await expect(row).toContainText(plaintext.split("_").slice(0, 2).join("_"));
    await expect(page.getByText(plaintext)).toHaveCount(0);
    await page.reload();
    await expect(page.getByRole("row", { name: new RegExp(keyName) })).toBeVisible();
    expect(await page.content()).not.toContain(plaintext);

    // The key works against the public API; revoking it stops that.
    const open = await page.request.get("/api/v1/open/locations", {
      headers: { Authorization: `Bearer ${plaintext}` },
    });
    expect(open.status()).toBe(200);
    await page
      .getByRole("row", { name: new RegExp(keyName) })
      .getByRole("button", { name: /^Revoke/ })
      .click();
    const confirm = page.getByRole("dialog", { name: `Revoke ${keyName}?` });
    await confirm.getByRole("button", { name: "Revoke" }).click();
    await expect(page.getByText(`${keyName} revoked`, { exact: true })).toBeVisible();
    await expect(page.getByRole("row", { name: new RegExp(keyName) })).toContainText("Revoked");
    const after = await page.request.get("/api/v1/open/locations", {
      headers: { Authorization: `Bearer ${plaintext}` },
    });
    expect(after.status()).toBe(401);

    // Webhooks: https only, the signing secret is shown once, a test event lands in the log.
    await tab(page, "Webhooks").click();
    await expect(page.getByRole("heading", { name: "Webhook endpoints", level: 2 })).toBeVisible();
    await expectAccessible(page);
    await page.getByRole("button", { name: "Add endpoint" }).first().click();
    const form = page.getByRole("dialog", { name: "Add endpoint" });
    await form.getByLabel("Web address").fill("http://example.com/hook");
    await form.getByRole("button", { name: "Add endpoint" }).click();
    await expect(form.getByText("Use https:// so messages cannot be read on the way.")).toBeVisible();
    await expect(form.getByText("Pick at least one event.")).toBeVisible();
    const hook = `https://example.com/e2e-${Date.now()}`;
    await form.getByLabel("Web address").fill(hook);
    await form.getByRole("checkbox", { name: "Check closed" }).check();
    await form.getByRole("button", { name: "Add endpoint" }).click();

    const secretDialog = page.getByRole("dialog", { name: "Signing secret" });
    const secret = await secretDialog.getByLabel("Signing secret").inputValue();
    expect(secret.length).toBeGreaterThan(16);
    await secretDialog.getByRole("button", { name: "I have saved it" }).click();
    await expect(secretDialog).toBeHidden();
    await expect(page.getByText(secret)).toHaveCount(0);

    const endpoint = page.getByRole("row").filter({ hasText: hook });
    await expect(endpoint).toContainText("Active");
    await endpoint.getByRole("button", { name: /^Send test/ }).click();
    await expect(page.getByText(/^Test (queued|delivered|failed)/)).toBeVisible();
    const log = page.getByRole("table", { name: "Delivery log" });
    await expect(log.getByRole("row").filter({ hasText: hook })).not.toHaveCount(0);
    await log
      .getByRole("row")
      .filter({ hasText: hook })
      .first()
      .getByRole("button", { name: /^Details/ })
      .click();
    const detail = page.getByRole("dialog", { name: "Delivery" });
    await expect(detail.getByRole("heading", { name: "Attempts" })).toBeVisible();
    await expect(detail.getByRole("button", { name: "Send again" })).toBeVisible();
    await expectAccessible(page);
    await page.keyboard.press("Escape");

    // Clean up the endpoint.
    await endpoint.getByRole("button", { name: /^Delete/ }).click();
    await page.getByRole("dialog", { name: "Delete this endpoint?" }).getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText("Endpoint deleted", { exact: true })).toBeVisible();
  });

  test("FIN-06: accounting is connected, an account is mapped, a day previews and reconciliation shows differences", async () => {
    await ownerAtIntegrations(page);
    await tab(page, "Accounting export (optional)").click();
    const connection = page.getByRole("region", { name: "Accounting connection" });
    const provider = connection.getByRole("definition").first();
    await expect(provider).toContainText("QuickBooks Online");
    await expect(provider.getByText("Connected", { exact: true })).toBeVisible();

    // Mapping: pick an account for one line and save.
    const mapping = page.getByRole("region", { name: "Account mapping" });
    await expect(mapping.getByText(/\d+ of \d+ mapped/)).toBeVisible();
    await expectAccessible(page);
    const first = mapping.getByRole("combobox").first();
    // Choose an account other than the one already saved, so there is something to save.
    const current = await first.inputValue();
    const options = await first.locator("option").evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value));
    const target = options.find((value) => value !== "" && value !== current) ?? "";
    expect(target).not.toBe("");
    await expect(mapping.getByRole("button", { name: "Save mapping" })).toBeDisabled();
    await first.selectOption(target);
    await expect(mapping.getByText("1 unsaved change")).toBeVisible();
    await mapping.getByRole("button", { name: "Save mapping" }).click();
    await expect(page.getByText("Account mapping saved", { exact: true })).toBeVisible();
    await expect(mapping.getByRole("button", { name: "Save mapping" })).toBeDisabled();

    // Journal preview for a finished day balances; a day in the future is refused client-side.
    const journal = page.getByRole("region", { name: "Journal entries" });
    await expect(journal.getByRole("table", { name: /^Journal entry for / })).toBeVisible();
    await journal.getByLabel("Business day").fill("2999-01-01");
    await expect(journal.getByText("Pick a finished business day.")).toBeVisible();
    await expectAccessible(page);

    // Reconciliation.
    await tab(page, "Export reconciliation (optional)").click();
    await expect(page.getByRole("heading", { name: "Reconciliation", level: 2 })).toBeVisible();
    const recon = page.getByRole("table", { name: "Reconciliation" });
    await expect(recon.getByRole("row")).not.toHaveCount(1);
    await expect(page.getByTestId("recon-summary")).toContainText(/matched/);
    await expectAccessible(page);
    await page.getByLabel("From", { exact: true }).fill("2026-12-31");
    await page.getByLabel("To", { exact: true }).fill("2026-12-01");
    await expect(page.getByRole("alert").filter({ hasText: "The end date is before the start date." })).toBeVisible();
  });

  test("INT-07: a partner item is mapped to the menu and the failure queue is empty", async () => {
    await ownerAtIntegrations(page);
    await tab(page, "Delivery").click();
    const stores = page.getByRole("table", { name: "Delivery stores" });
    await expect(stores.getByRole("row").filter({ hasText: "Uber Eats" })).toContainText("demo-ubereats-downtown");
    await expectAccessible(page);

    // The seeded order waits on "Chef's special": match it to a menu item.
    const mapping = page.getByRole("region", { name: "Menu mapping" });
    await mapping.getByRole("checkbox", { name: "Only unmatched" }).check();
    const row = mapping.getByRole("row").filter({ hasText: "Chef's special" });
    await expect(row).toBeVisible();
    const select = row.getByRole("combobox");
    const names = await select.locator("option").allTextContents();
    const item = names.find((n) => n !== "Not mapped" && n !== "") ?? "";
    expect(item).not.toBe("");
    await select.selectOption({ label: item });
    await expect(page.getByText("Chef's special matched", { exact: true })).toBeVisible();
    await mapping.getByRole("checkbox", { name: "Only unmatched" }).uncheck();
    await expect(mapping.getByRole("row").filter({ hasText: "Chef's special" }).getByRole("combobox")).toHaveValue(
      /.+/,
    );

    // Adding a store: the form validates before it calls the server.
    await page.getByRole("button", { name: "Add store" }).first().click();
    const form = page.getByRole("dialog", { name: "Add store" });
    await form.getByRole("button", { name: "Add store" }).click();
    await expect(form.getByText("Enter the store ID.")).toBeVisible();
    await form.getByLabel("Store ID").fill("e2e-doordash");
    await form.getByLabel("Enabled").check();
    await form.getByRole("button", { name: "Add store" }).click();
    await expect(form.getByText("Enter the webhook secret before switching this on.")).toBeVisible();
    await form.getByRole("button", { name: "Cancel" }).click();

    await tab(page, "Failure queue").click();
    await expect(page.getByRole("heading", { name: "Failure queue", level: 2 })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Nothing waiting" })).toBeVisible();
    await page.getByLabel("Show").selectOption("done");
    await expectAccessible(page);
  });

  test("INT-09: Reserve with Google settings validate, save and persist", async () => {
    await ownerAtIntegrations(page);
    await tab(page, "Google Reserve").click();
    await expect(page.getByRole("heading", { name: "Reserve with Google", level: 2 })).toBeVisible();
    await expect(page.getByText("demo-google-downtown", { exact: true })).toBeVisible();
    await expectAccessible(page);

    const settings = page.getByRole("region", { name: "Bookable times" });
    await settings.getByLabel("Minutes between times").fill("7");
    await expect(settings.getByText("Use a multiple of 5, up to 240.")).toBeVisible();
    await settings.getByLabel("Minutes between times").fill("15");
    await settings.getByLabel("Service ends at").fill("16:00");
    await expect(settings.getByText("The day must end after it starts.")).toBeVisible();
    await settings.getByLabel("Service ends at").fill("21:00");
    await settings.getByLabel("Largest party").fill("10");
    await expect(settings.getByText("16 times offered each day.")).toBeVisible();
    await settings.getByRole("button", { name: "Save settings" }).click();
    await expect(page.getByText("Bookable times saved", { exact: true })).toBeVisible();

    await page.reload();
    await expect(page.getByLabel("Largest party")).toHaveValue("10");
    await expect(page.getByLabel("Minutes between times")).toHaveValue("15");
    await expect(page.getByRole("heading", { name: "Bookings from Google" })).toBeVisible();
    await expectAccessible(page);
  });

  test("FIN-06: the owner disconnects accounting and connects again through the provider sign-in hand-off", async () => {
    await nav(page, "Integrations").click();
    await tab(page, "Accounting export (optional)").click();
    await page.getByRole("button", { name: "Disconnect" }).click();
    await page
      .getByRole("dialog", { name: "Disconnect accounting?" })
      .getByRole("button", { name: "Disconnect" })
      .click();
    await expect(page.getByRole("heading", { name: "Not connected" })).toBeVisible();
    await expect(page.getByRole("region", { name: "Account mapping" })).toHaveCount(0);
    await expectAccessible(page);

    await page.getByRole("button", { name: "Connect" }).click();
    const sheet = page.getByRole("dialog", { name: "Connect" });
    // The code can only be entered once ORION has issued a sign-in link for this attempt.
    await expect(sheet.getByLabel("Authorization code")).toBeDisabled();
    await sheet.getByRole("button", { name: "Get sign-in link" }).click();
    await expect(sheet.getByRole("link", { name: "Open QuickBooks Online sign-in in a new tab" })).toBeVisible();
    await expectAccessible(page);

    await sheet.getByRole("button", { name: "Connect" }).click();
    await expect(sheet.getByText("Enter the code the provider gave you.")).toBeVisible();
    await sheet.getByLabel("Authorization code").fill("not-the-code");
    await sheet.getByRole("button", { name: "Connect" }).click();
    await expect(sheet.getByRole("alert").filter({ hasText: /rejected/i })).toBeVisible();
    // Each sign-in link is good for one attempt: a failed code needs a fresh link.
    await expect(sheet.getByLabel("Authorization code")).toBeDisabled();
    await sheet.getByRole("button", { name: "Get sign-in link" }).click();
    await sheet.getByLabel("Authorization code").fill("fake-code");
    await sheet.getByRole("button", { name: "Connect" }).click();
    await expect(page.getByText("Connected to QuickBooks Online", { exact: true })).toBeVisible();
    // The saved mapping survived the disconnect.
    await expect(page.getByRole("region", { name: "Account mapping" }).getByText(/\d+ of \d+ mapped/)).toBeVisible();
  });

  test("a general manager sees accounting and partners but not API keys", async ({ page }) => {
    await signIn(page, "gm");
    await nav(page, "Integrations").click();
    await expect(page).toHaveURL(/\/integrations\/accounting$/);
    await expect(tab(page, "API keys")).toHaveCount(0);
    await expect(tab(page, "Webhooks")).toHaveCount(0);
    await expect(tab(page, "Delivery")).toBeVisible();

    // The owner-only mapping and connection controls are read-only for a GM.
    await expect(page.getByRole("button", { name: "Disconnect" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Save mapping" })).toHaveCount(0);

    // A direct visit to an owner-only screen shows a plain no-access state.
    await page.goto(page.url().replace(/accounting$/, "api"));
    await expect(page.getByRole("heading", { name: "You don't have access to this page" })).toBeVisible();
  });
});
