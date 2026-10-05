import { expect, test, type Browser, type BrowserContext, type Page } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

/**
 * R3 desk screens: Guest DNA and loyalty on the guest profile (GST-02, GST-03), the loyalty program
 * (GST-03), segments and campaigns (GST-04), the menu engineering matrix (MNU-06, J-13) and Pulse (AI-PULSE).
 * Reads the demo seed (`seed_demo` adds guests with visit history, rewards, surveys and a win-back draft).
 */

function nav(page: Page, name: string | RegExp) {
  return page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name }).click();
}

test("GST-02 and GST-03: a guest's DNA and points on the profile, with a manager adjustment", async ({ page }) => {
  await signIn(page, "gm");
  await nav(page, "Guests");
  await page.getByLabel("Search guests").fill("Alan");
  await page.getByRole("button", { name: /Alan Turing/ }).click();

  const dna = page.getByRole("region", { name: "Guest DNA" }).or(page.locator('[aria-labelledby="guest-dna-title"]'));
  await expect(dna.getByRole("heading", { name: "Guest DNA" })).toBeVisible();
  await expect(dna.getByText("Agreed to marketing")).toBeVisible();
  await expect(dna.getByText("Lifetime spend")).toBeVisible();
  await expect(dna.getByText(/^Every \d+ days?$/)).toBeVisible();

  const loyalty = page.locator('[aria-labelledby="guest-loyalty-title"]');
  await expect(loyalty.getByRole("heading", { name: "Loyalty" })).toBeVisible();
  await expect(loyalty.getByText("Points", { exact: true }).first()).toBeVisible();
  await expect(loyalty.getByText("180").first()).toBeVisible();
  await expectAccessible(page);

  await loyalty.getByRole("button", { name: "Adjust points" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Adjust points" }).click();
  await expect(dialog.getByText("Enter a whole number other than zero.")).toBeVisible();
  await expect(dialog.getByText("Say why you are adjusting the points.")).toBeVisible();
  await dialog.getByLabel("Points", { exact: true }).fill("60");
  await dialog.getByLabel("Reason").fill("Goodwill after a slow table");
  await dialog.getByRole("button", { name: "Adjust points" }).click();
  await expect(page.getByRole("status").getByText("Points adjusted. New balance: 240.")).toBeVisible();
  await expect(loyalty.getByText("Goodwill after a slow table")).toBeVisible();
});

test("GST-03: tiers and rewards are managed on the Loyalty page", async ({ page }) => {
  await signIn(page, "gm");
  await nav(page, "Loyalty");
  await expect(page.getByRole("heading", { name: "Loyalty", level: 1 })).toBeVisible();
  await expect(page.getByRole("table", { name: "Rewards" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Free dessert", exact: true })).toBeVisible();
  await expect(page.getByText("Needs a manager").first()).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("button", { name: "New reward" }).click();
  const sheet = page.getByRole("dialog");
  await sheet.getByRole("button", { name: "Create reward" }).click();
  await expect(sheet.getByText("Give it a name.")).toBeVisible();
  await sheet.getByLabel("Reward", { exact: true }).fill("Free coffee");
  await sheet.getByLabel("Points cost").fill("120");
  await sheet.getByLabel(/Value off the check/).fill("4.50");
  await sheet.getByRole("button", { name: "Create reward" }).click();
  await expect(page.getByText("Free coffee saved.").first()).toBeVisible();
  await expect(page.getByRole("cell", { name: "Free coffee", exact: true })).toBeVisible();

  const tiers = page.getByRole("table", { name: "Tiers" });
  await expect(tiers).toBeVisible();
  await expect(tiers.getByRole("cell", { name: "Gold", exact: true })).toBeVisible();
});

test("GST-04: build a segment with a live audience count, then a draft campaign for it", async ({ page }) => {
  await signIn(page, "gm");
  await nav(page, "Campaigns");
  await expect(page.getByRole("heading", { name: "Campaigns", level: 1 })).toBeVisible();
  await expect(page.getByRole("cell", { name: "We miss you", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Regulars, not seen in 45 days", exact: true }).first()).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("button", { name: "New segment" }).click();
  const sheet = page.getByRole("dialog");
  await sheet.getByLabel("Segment name").fill("Frequent guests");
  await sheet.getByLabel("At least this many visits").fill("5");
  await expect(sheet.getByText(/\d+ guests? match?/)).toBeVisible();
  await expect(sheet.getByText("Guests without marketing consent are never counted or messaged.")).toBeVisible();
  await sheet.getByLabel("At most this many visits").fill("2");
  await sheet.getByRole("button", { name: "Create segment" }).click();
  await expect(sheet.getByText("Must be at least the minimum.")).toBeVisible();
  await sheet.getByLabel("At most this many visits").fill("");
  await sheet.getByRole("button", { name: "Create segment" }).click();
  await expect(page.getByRole("status").getByText("Frequent guests saved.")).toBeVisible();

  await page.getByRole("button", { name: "New campaign" }).click();
  const form = page.getByRole("dialog");
  await form.getByRole("button", { name: "Save draft" }).click();
  await expect(form.getByText("Choose who it goes to.")).toBeVisible();
  await form.getByLabel("Campaign name").fill("Thanks for coming");
  await form.getByLabel("Audience").selectOption({ label: "Frequent guests" });
  await form.getByLabel("Subject").fill("A thank-you from us");
  await form.getByLabel("Message").fill("Hi {first_name}, thanks for being a regular.");
  await form.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByRole("status").getByText("Thanks for coming saved as a draft.")).toBeVisible();

  // Sending asks first and names the audience; this journey stops at the confirmation.
  await page.getByRole("button", { name: "Send Thanks for coming" }).click();
  const send = page.getByRole("dialog");
  await expect(send.getByText(/who agreed to marketing and have not unsubscribed/)).toBeVisible();
  await send.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("cell", { name: "Thanks for coming", exact: true })).toBeVisible();
});

test("J-13 and MNU-06: the menu engineering matrix places items and offers price suggestions", async ({ page }) => {
  await signIn(page, "gm");
  await nav(page, "Menu");
  await page.getByRole("link", { name: "Engineering" }).click();
  await expect(page.getByRole("heading", { name: "Menu", level: 1 })).toBeVisible();

  const matrix = page.getByRole("heading", { name: "Menu engineering matrix" });
  const empty = page.getByRole("heading", { name: "Not enough sales yet" });
  await expect(matrix.or(empty)).toBeVisible();
  if (await matrix.isVisible()) {
    for (const name of ["Stars", "Plowhorses", "Puzzles", "Dogs"]) {
      await expect(page.getByRole("heading", { name })).toBeVisible();
    }
    await expect(page.getByText("Left to right is popularity, bottom to top is margin per plate.")).toBeVisible();
  }
  await expect(page.getByRole("heading", { name: "Suggestions", exact: true })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /Show suggestions at the POS/ })).toBeVisible();

  // A plowhorse comes with a price suggestion: the new price is editable inside the 8% bound, and
  // approving asks first. This journey stops at the confirmation so later journeys keep their prices.
  const price = page
    .getByRole("list", { name: "Alerts" })
    .getByRole("article")
    .filter({ hasText: /^.*Raise .* from/ })
    .first();
  await expect(price).toBeVisible();
  await expect(price.getByText("Current price")).toBeVisible();
  const field = price.getByLabel("New price");
  const suggested = await field.inputValue();
  await field.fill("999.00");
  await expect(price.getByText(/^Pick a price between/)).toBeVisible();
  await expect(price.getByRole("button", { name: "Approve" })).toBeDisabled();
  await field.fill(suggested);
  await expectAccessible(page);
  await price.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("dialog").getByText(/recorded in the audit log/)).toBeVisible();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();
});

test("AI-PULSE: a win-back draft is reviewed and approved into a draft campaign, never sent", async ({ page }) => {
  await signIn(page, "gm");
  await nav(page, "Pulse");
  await expect(page.getByRole("heading", { name: "Pulse", level: 1 })).toBeVisible();
  await expect(page.getByRole("heading", { name: "What guests say" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Ratings by number of stars" })).toBeVisible();
  await expect(page.getByText("Slow kitchen on a quiet night.")).toBeVisible();
  await page
    .getByRole("region", { name: "What guests say" })
    .getByLabel("Show")
    .selectOption({ label: "Low ratings (3 stars or fewer)" });
  await expect(page.getByText("Loved the burger and the staff.")).toBeHidden();
  await expectAccessible(page);

  const feed = page.getByRole("list", { name: "Alerts" });
  const winback = feed.getByRole("article").filter({ hasText: "haven't been back" }).first();
  if (await winback.count()) {
    await expect(winback.getByText(/Nothing is sent until you send it from Campaigns/)).toBeVisible();
    await winback.getByRole("button", { name: "Approve" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Approve" }).click();
    await expect(
      page.getByRole("status").getByText("Draft campaign created. Review and send it from Campaigns."),
    ).toBeVisible();
    await nav(page, "Campaigns");
    await expect(page.getByRole("cell", { name: /^Win-back/ }).first()).toBeVisible();
    await expect(page.getByText("Draft").first()).toBeVisible();
  }
});

async function registerPosTablet(browser: Browser): Promise<{ context: BrowserContext; pos: Page }> {
  const desk = await browser.newContext();
  const page = await desk.newPage();
  await signIn(page, "gm");
  await nav(page, "Devices");
  await page.getByRole("button", { name: "Add device" }).first().click();
  await page.getByRole("radio", { name: "POS terminal" }).check();
  await page.getByRole("button", { name: "Create code" }).click();
  const code = (await page.locator(".font-mono.text-display").textContent())?.trim() ?? "";
  expect(code).toMatch(/^[A-Z0-9]{8}$/);
  await desk.close();

  const context = await browser.newContext({ viewport: { width: 1180, height: 820 } });
  const pos = await context.newPage();
  await pos.goto("/pos");
  await pos.getByLabel("Registration code").fill(code);
  await pos.getByLabel("Device name").fill("E2E R3 POS");
  await pos.getByRole("button", { name: "Register tablet" }).click();
  await expect(pos.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
  return { context, pos };
}

test("POS-10 and GST-03: a server adds an upsell with one tap, then puts a guest on the check and uses a reward", async ({
  browser,
}) => {
  test.setTimeout(90_000);
  const { context, pos } = await registerPosTablet(browser);
  const panel = pos.getByRole("complementary", { name: /^Check for/ });
  for (const digit of "5000") await pos.getByRole("button", { name: `Digit ${digit}` }).click();
  await expect(pos.getByRole("heading", { name: "Tables", level: 1 })).toBeVisible();

  await pos.getByRole("button", { name: /^Table P2,/ }).click();
  const seatDialog = pos.getByRole("dialog", { name: "Table P2" });
  await seatDialog.getByRole("button", { name: "More guests" }).click();
  await seatDialog.getByRole("button", { name: "Seat and start order" }).click();
  await expect(panel.getByRole("heading", { name: "Table P2" })).toBeVisible();

  await pos.getByRole("navigation", { name: "Menu categories" }).getByRole("button", { name: "Mains" }).click();
  await pos
    .getByRole("region", { name: "Menu items" })
    .getByRole("button", { name: /^Bistro burger/ })
    .click();
  const sheet = pos.getByRole("dialog", { name: "Bistro burger" });
  await sheet.getByRole("radio", { name: "Medium rare" }).click();
  await sheet.getByRole("button", { name: "Add to check" }).click();
  await expect(panel.getByText("Medium rare")).toBeVisible();

  // POS-10: "goes well with" appears for what is on the check; one tap adds it.
  const strip = pos.getByRole("region", { name: "Goes well with" });
  await expect(strip).toBeVisible();
  await expectAccessible(pos);
  const suggestion = strip.getByRole("button").first();
  const label = (await suggestion.getAttribute("aria-label")) ?? "";
  const name = /^Add (.+?), often ordered with/.exec(label)?.[1] ?? "";
  expect(name).not.toBe("");
  await suggestion.click();
  const modifiers = pos.getByRole("dialog", { name });
  if (await modifiers.isVisible()) {
    // Items with required choices open their options first, like a tap on the menu grid.
    await modifiers.getByRole("radio").first().click();
    await modifiers.getByRole("button", { name: "Add to check" }).click();
  }
  await expect(panel.getByRole("button", { name: new RegExp(name) })).toBeVisible();

  // GST-03: attach a guest, see their points, redeem a reward as a discount.
  await panel.getByRole("button", { name: "More actions" }).click();
  await pos.getByRole("dialog").getByRole("button", { name: "Guest and rewards" }).click();
  await pos.getByLabel("Find the guest").fill("Ada");
  await pos.getByRole("button", { name: /Ada Lovelace/ }).click();
  await expect(pos.getByRole("status").getByText("Ada Lovelace is on this check.")).toBeVisible();
  await expect(pos.getByText(/\d[\d,]* points/).first()).toBeVisible();
  await expectAccessible(pos);
  await pos.getByRole("button", { name: "Use reward: $5 off your check" }).click();
  await expect(pos.getByRole("status").getByText("$5 off your check applied to the check.")).toBeVisible();
  await expect(panel.getByText(/Reward: \$5 off your check/)).toBeVisible();

  await context.close();
});
