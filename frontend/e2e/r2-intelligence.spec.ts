import { expect, test, type Browser, type Page } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

/**
 * R2 intelligence screens: the alerts feed (PLT-07), Vault (AI-VAULT), Atlas forecast, orders and
 * prep (AI-ATLAS), Vanguard schedule suggestions (AI-VANGUARD, STF-07), and the Host hooks
 * (AI-HOST: table suggestion, waitlist ETA, no-show risk).
 * Reads the demo seed (`seed_demo` generates a suggested order, a draft week and warnings).
 */

function nav(page: Page, name: string | RegExp) {
  return page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name }).click();
}

test("PLT-07 and AI-ATLAS: the feed explains a suggested order, which is approved into a draft purchase order", async ({
  page,
}) => {
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  await nav(page, /^Alerts/);
  await expect(page.getByRole("heading", { name: "Alerts", level: 1 })).toBeVisible();

  const feed = page.getByRole("list", { name: "Alerts" });
  const order = feed.getByRole("article").filter({ hasText: "Order" }).filter({ hasText: "items from" }).first();
  await expect(order).toBeVisible();
  await expect(order.getByText("Forecast usage over the")).toBeVisible();
  await expect(order.getByRole("table", { name: "Suggested order lines" })).toBeVisible();
  await order.getByText(/^Evidence \(/).click();
  await expect(order.getByText("Lead time days")).toBeVisible();
  await expectAccessible(page);

  // Approving runs the real action as the GM: a draft PO the buyer can still edit.
  const title = (await order.getByRole("heading", { level: 2 }).textContent()) ?? "";
  await order.getByRole("button", { name: "Approve" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/Nothing is sent or published automatically/)).toBeVisible();
  await dialog.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText(/Draft purchase order .* created/).first()).toBeVisible();
  await expect(feed.getByRole("heading", { level: 2, name: title })).toBeHidden();

  await page.goto(page.url().replace(/\/alerts.*/, "/inventory/purchase-orders"));
  await expect(page.getByRole("heading", { name: "Purchase orders" }).first()).toBeVisible();
  await expect(page.getByText("Harbor Food Supply").first()).toBeVisible();
});

test("AI-VANGUARD / STF-07: the draft week is reviewed on the schedule and approved as draft shifts, never published", async ({
  page,
}) => {
  await signIn(page, "gm");
  await nav(page, "Schedule");
  await expect(page.getByRole("heading", { name: "Schedule", level: 1 })).toBeVisible();
  await page.getByRole("tab", { name: /^Suggestions/ }).click();

  const feed = page.getByRole("list", { name: "Alerts" });
  const understaffed = feed
    .getByRole("article")
    .filter({ hasText: /understaffed/ })
    .first();
  if (await understaffed.count()) {
    await expect(understaffed.getByText("person-hours needed", { exact: false })).toBeVisible();
    await understaffed.getByText(/^Evidence \(/).click();
    await expect(understaffed.getByText("Short")).toBeVisible();
  }
  const draft = feed
    .getByRole("article")
    .filter({ hasText: /^.*Draft schedule for the week of/ })
    .first();
  await expect(draft).toBeVisible();
  await draft.getByText(/proposed shifts?/).click();
  await expect(draft.getByText(/Nothing is published to staff until you publish the week/)).toBeVisible();
  await expectAccessible(page);
  // Review only: approving would add shifts to a week other journeys edit, so it is covered by the API tests.
  await draft.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("dialog").getByText(/recorded in the audit log/)).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
});

test("PLT-07: a snoozed alert leaves the open feed and can still be dismissed with a reason", async ({ page }) => {
  await signIn(page, "gm");
  await nav(page, /^Alerts/);
  const feed = page.getByRole("list", { name: "Alerts" });
  await page.getByLabel("From", { exact: true }).selectOption("vanguard");
  const card = feed.getByRole("article").first();
  await expect(card).toBeVisible();
  const title = (await card.getByRole("heading", { level: 2 }).textContent()) ?? "";

  await card.getByRole("button", { name: "Snooze" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Snooze" }).click();
  await expect(feed.getByRole("heading", { level: 2, name: title })).toBeHidden();

  await page.getByLabel("Show").selectOption("snoozed");
  const snoozed = feed.getByRole("article").filter({ hasText: title });
  await expect(snoozed.getByText(/^Back /)).toBeVisible();
  await snoozed.getByRole("button", { name: /^(Dismiss|Mark as handled)$/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/Why\?/).fill("Checked, a training shift");
  await expectAccessible(page);
  await dialog.getByRole("button", { name: /^(Dismiss|Mark as handled)$/ }).click();
  await expect(feed.getByRole("heading", { level: 2, name: title })).toBeHidden();

  // The dismissal is kept with its reason.
  await page.getByLabel("Show").selectOption("dismissed");
  const kept = feed.getByRole("article").filter({ hasText: title });
  await expect(kept.getByText("Reason: Checked, a training shift")).toBeVisible();
});

test("AI-VAULT, AI-ATLAS forecast and prep: each screen loads with its explanation and is accessible", async ({
  page,
}) => {
  await signIn(page, "gm");
  await nav(page, "Vault");
  await expect(page.getByRole("heading", { name: "Vault", level: 1 })).toBeVisible();
  await expect(page.getByText(/A flag is a reason to look, not a finding/)).toBeVisible();
  await expect(page.getByRole("list", { name: "Alerts" }).or(page.getByText("No flags"))).toBeVisible();
  await expectAccessible(page);

  await nav(page, "Forecast");
  await expect(page.getByRole("heading", { name: "Forecast", level: 1 })).toBeVisible();
  // The demo bistro is closed Mondays, so a Monday has no forecast: step to the next day.
  const covers = page.getByText("Expected covers", { exact: true });
  const closed = page.getByText("No forecast for this day yet");
  await expect(covers.or(closed)).toBeVisible();
  if (await closed.isVisible()) await page.getByRole("button", { name: "Next day" }).click();
  await expect(covers).toBeVisible();
  await expect(page.getByRole("heading", { name: "What drives this forecast" })).toBeVisible();
  await expect(page.getByText(/Baseline: \d+ same weekdays?/)).toBeVisible();
  await expect(page.getByRole("table", { name: /Expected covers by hour/ })).toBeVisible();
  await expect(page.getByRole("table", { name: /Expected portions by item/ })).toBeVisible();
  await expectAccessible(page);

  // Another day shows an empty state with the reason, not an error.
  await page.getByRole("textbox", { name: "Day" }).fill("2020-01-06");
  await expect(page.getByText("No forecast for this day yet")).toBeVisible();

  await page.getByRole("tab", { name: "Suggested orders" }).click();
  await expect(page.getByRole("list", { name: "Alerts" }).or(page.getByText("No suggested orders"))).toBeVisible();
  await page.getByRole("tab", { name: "Prep list" }).click();
  await expect(
    page.getByRole("heading", { name: /^Prep for / }).or(page.getByText("No generated prep list")),
  ).toBeVisible();
  await expectAccessible(page);
});

/** A GM issues a host-stand code; a new tablet registers with it and the host signs in. */
async function openHostStand(gm: Page, browser: Browser, deviceName: string) {
  await nav(gm, "Devices");
  await gm.getByRole("button", { name: "Add device" }).first().click();
  await gm.getByRole("radio", { name: "Host stand" }).check();
  await gm.getByRole("button", { name: "Create code" }).click();
  const code = (await gm.locator(".font-mono.text-display").textContent())?.trim() ?? "";
  expect(code).toMatch(/^[A-Z0-9]{8}$/);
  await gm.getByRole("dialog").getByRole("button", { name: "Close" }).last().click();

  const tablet = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const host = await tablet.newPage();
  await host.goto("/host");
  await host.getByLabel("Registration code").fill(code);
  await host.getByLabel("Device name").fill(deviceName);
  await host.getByRole("button", { name: "Register tablet" }).click();
  await expect(host.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
  for (const digit of "7000") await host.getByRole("button", { name: `Digit ${digit}` }).click();
  await expect(host.getByRole("heading", { name: "Floor", exact: true })).toBeVisible();
  return { tablet, host };
}

test("AI-HOST: no-show risk on the reservation desk, and table suggestion with waitlist ETA at the host stand", async ({
  page,
  browser,
}) => {
  await signIn(page, "gm");
  await nav(page, "Reservations");
  await expect(page.getByRole("heading", { name: "Reservations", level: 1 })).toBeVisible();
  const row = page.getByRole("row", { name: /Ada Lovelace/ });
  // The seeded bookings are the next evening slots on the real clock. After midnight (before the
  // business-day cutoff) the desk still shows last night's service, so step to the day they are on.
  await expect(page.getByRole("table").or(page.getByText("No bookings this day"))).toBeVisible();
  if (!(await row.isVisible())) await page.getByRole("button", { name: "Next day" }).click();
  await expect(row.getByText(/no-show risk/)).toBeVisible();
  await expect(row.getByText(/^Why: /)).toBeVisible();
  await expectAccessible(page);

  const { tablet, host } = await openHostStand(page, browser, "Host stand AI");
  await host.getByRole("button", { name: "Add to waitlist" }).first().click();
  const form = host.getByRole("dialog");
  await form.getByLabel("Name").fill("Barbara Liskov");
  await form.getByLabel("Mobile number").fill("+15550100124");
  await form.getByRole("button", { name: "Add to waitlist" }).click();
  await expect(form).toBeHidden();

  await host.getByRole("tab", { name: /Waitlist/ }).click();
  const panel = host.getByRole("tabpanel");
  await expect(panel.getByText("Barbara Liskov")).toBeVisible();
  await expect(panel.getByText(/About \d+ min|Table ready now|No estimate yet/)).toBeVisible();

  await panel.getByRole("button", { name: "Seat Barbara Liskov" }).click();
  const suggestions = host.getByRole("region", { name: "Suggested tables" });
  await expect(suggestions).toBeVisible();
  await expect(suggestions.getByText(/usually stays about \d+ min/)).toBeVisible();
  await expectAccessible(host);
  const use = suggestions.getByRole("button", { name: /^Use / }).first();
  if (await use.count()) {
    await use.click();
    await expect(use).toHaveAttribute("aria-pressed", "true");
    await expect(
      host.getByRole("region", { name: "Seating a party" }).getByRole("button", { name: /^Seat at / }),
    ).toBeEnabled();
  }
  await host.getByRole("button", { name: "Cancel" }).first().click();
  await panel.getByRole("button", { name: "Remove Barbara Liskov" }).click();
  await tablet.close();
});
