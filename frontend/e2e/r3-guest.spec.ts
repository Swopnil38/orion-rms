import { expect, test, type Browser, type BrowserContext, type Page } from "@playwright/test";

import { addDays, todayIn } from "../src/lib/public/time";

import { expectAccessible, signIn } from "./helpers";
import { mintSurveyToken, mintUnsubscribeToken, surveyRow } from "./support";

/**
 * R3 guest web, all unauthenticated except where staff act: FOH-05 online booking widget and manage link,
 * FOH-06 QR table page with staff confirmation at the POS, GST-05 feedback and unsubscribe pages.
 * Mutates demo data: run against a freshly seeded database. Guest pages are driven at phone width.
 */

const PHONE = { width: 390, height: 844 };
const SLUG = "demo-bistro";
const TZ = "America/New_York";
// A dev server compiles each route on first visit; later assertions use the default timeout.
const FIRST_VISIT = { timeout: 30_000 };

async function guestPage(browser: Browser): Promise<{ context: BrowserContext; page: Page }> {
  const context = await browser.newContext({ viewport: PHONE });
  return { context, page: await context.newPage() };
}

/** Three days out is beyond the 24 h change cutoff; skips a weekday the restaurant is closed. */
async function pickDayWithSlots(page: Page) {
  const slots = page.getByRole("radiogroup", { name: "Time" });
  for (let offset = 3; offset < 10; offset++) {
    await page.getByLabel("Date").fill(addDays(todayIn(TZ), offset));
    const found = await slots
      .or(page.getByText(/No tables are free/))
      .first()
      .waitFor({ timeout: 10_000 })
      .then(() => slots.isVisible());
    if (found) break;
  }
  await expect(slots).toBeVisible();
  return slots;
}

// --- FOH-05 ---------------------------------------------------------------------------------------

test("FOH-05: a guest books a table online, then changes and cancels it from the manage link", async ({ browser }) => {
  const { context, page } = await guestPage(browser);
  await page.goto(`/book/${SLUG}`);
  await expect(page.getByRole("heading", { level: 1, name: /Book a table at Demo Bistro/ })).toBeVisible();
  await expect(page.getByText("Free cancellation or changes up to 24 hours before.")).toBeVisible();
  await expectAccessible(page);

  const slots = await pickDayWithSlots(page);

  // Nothing is sent until the form is complete, and each problem is named.
  await page.getByRole("button", { name: "Book table" }).click();
  await expect(page.getByText("Choose a time.")).toBeVisible();
  await expect(page.getByText("Enter your name.")).toBeVisible();
  await expect(page.getByText("Give a phone number or an email.")).toBeVisible();
  await expectAccessible(page);

  await slots.locator("[role=radio]:not([disabled])").first().click();
  await page.getByLabel("Name").fill("Edsger Dijkstra");
  await page.getByLabel("Email").fill("edsger@example.com");
  await page.getByLabel("Occasion").selectOption("anniversary");
  await page.getByRole("button", { name: "Book table" }).click();

  await expect(page.getByRole("heading", { name: "You are booked" })).toBeVisible();
  await expect(page.getByText("2 guests")).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("link", { name: "Manage this booking" }).click();
  await expect(page.getByRole("heading", { name: "Your booking" })).toBeVisible(FIRST_VISIT);
  await expect(page.getByText(/Booked|Confirmed/).first()).toBeVisible();
  await expect(page.getByText(/You can change or cancel for free until/)).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("button", { name: "Change date, time or guests" }).click();
  const change = page.getByRole("dialog", { name: "Change your booking" });
  await change.getByRole("button", { name: "One more guest" }).click();
  await expectAccessible(page);
  await change.getByRole("button", { name: "Save change" }).click();
  await expect(change).toBeHidden();
  await expect(page.getByText("3 guests")).toBeVisible();

  await page.getByRole("button", { name: "Cancel booking" }).click();
  const confirm = page.getByRole("dialog", { name: "Cancel this booking?" });
  await confirm.getByRole("button", { name: "Cancel booking" }).click();
  await expect(page.getByText("This booking was canceled.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Change date, time or guests" })).toHaveCount(0);
  await context.close();
});

test("FOH-05: a deposit date asks for a card, and a card the gateway has not confirmed does not secure the table", async ({
  browser,
}) => {
  // Staff switch deposits on for this test (and off again), exactly as the settings API allows.
  const desk = await browser.newContext();
  const gm = await desk.newPage();
  await signIn(gm, "gm");
  const locationId = /\/m\/([0-9a-f-]+)/.exec(gm.url())?.[1] ?? "";
  await gm.request.get("/api/v1/auth/csrf");
  const csrf = (await desk.cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  const setDeposit = async (perCover: number) => {
    const res = await gm.request.put(`/api/v1/locations/${locationId}/public/settings`, {
      headers: { "X-CSRFToken": csrf, "Idempotency-Key": `e2e-deposit-${perCover}-${Date.now()}` },
      data: { deposit_per_cover: perCover, booking_max_days_ahead: perCover > 0 ? 7 : 60 },
    });
    expect(res.ok(), `${res.status()} ${await res.text()}`).toBeTruthy();
  };

  await setDeposit(500);
  try {
    const { context, page } = await guestPage(browser);
    await page.goto(`/book/${SLUG}`);
    const slots = await pickDayWithSlots(page);
    await expect(page.getByText("A deposit of $10.00 is held on your card to secure this booking.")).toBeVisible();
    await slots.locator("[role=radio]:not([disabled])").first().click();
    await page.getByLabel("Name").fill("Barbara Liskov");
    await page.getByLabel("Phone").fill("+15550100777");
    await page.getByRole("button", { name: "Continue to deposit" }).click();

    await expect(page.getByRole("heading", { name: "Secure your booking" })).toBeVisible();
    await expect(page.getByText(/no card is charged/i)).toBeVisible();
    await expectAccessible(page);
    await page.getByRole("button", { name: "Hold $10.00 and confirm" }).click();
    // The demo gateway cannot be completed from a browser, so the server answers that the card is not
    // confirmed; the guest is told and the table is not treated as secured.
    await expect(page.getByText("Your card has not been confirmed yet.")).toBeVisible();
    await expect(page.getByRole("heading", { name: "You are booked" })).toHaveCount(0);
    await context.close();
  } finally {
    await setDeposit(0);
    await desk.close();
  }
});

test("FOH-05: a link or restaurant that does not exist says so plainly", async ({ browser }) => {
  const { context, page } = await guestPage(browser);
  await page.goto("/book/no-such-restaurant");
  await expect(page.getByRole("heading", { name: "This link no longer works" })).toBeVisible();
  await expectAccessible(page);
  await page.goto("/book/manage/not-a-real-token");
  await expect(page.getByRole("heading", { name: "This link no longer works" })).toBeVisible();
  await context.close();
});

// --- GST-05 ---------------------------------------------------------------------------------------

test("GST-05: a guest rates in one tap, adds a comment, and the answer is recorded", async ({ browser }) => {
  const token = mintSurveyToken();
  const { context, page } = await guestPage(browser);
  await page.goto(`/feedback/${token}`);
  await expect(page.getByRole("heading", { name: "How was Demo Bistro Downtown?" })).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("radio", { name: "4 out of 5, Very good" }).click();
  await expect(page.getByRole("heading", { name: "Thank you for your feedback" })).toBeVisible();
  await expect(page.getByRole("radio", { name: "4 out of 5, Very good" })).toBeChecked();
  expect(surveyRow(token)).toMatchObject({ rating: 4, status: "answered" });
  await expectAccessible(page);

  await page.getByLabel("Tell us more (optional)").fill("Lovely evening <b>thanks</b>");
  await page.getByRole("button", { name: "Send comment" }).click();
  await expect(page.getByText("Your comment was sent to the team.")).toBeVisible();
  expect(surveyRow(token)).toMatchObject({ rating: 4, comment: "Lovely evening <b>thanks</b>" });

  // The same link keeps working within its window: change the rating.
  await page.reload();
  await expect(page.getByRole("radio", { name: "4 out of 5, Very good" })).toBeChecked();
  await page.getByRole("radio", { name: "2 out of 5, Fair" }).click();
  await expect(page.getByRole("radio", { name: "2 out of 5, Fair" })).toBeChecked();
  expect(surveyRow(token).rating).toBe(2);

  await page.goto("/feedback/not-a-real-token");
  await expect(page.getByRole("heading", { name: "This link no longer works" })).toBeVisible();
  await context.close();
});

test("GST-05: unsubscribe asks first, then switches the channel off", async ({ browser }) => {
  const token = mintUnsubscribeToken("email", "e2e-guest@example.com");
  const { context, page } = await guestPage(browser);
  await page.goto(`/unsubscribe/${token}`);
  await expect(page.getByRole("heading", { name: "Unsubscribe", exact: true })).toBeVisible(FIRST_VISIT);
  await expect(page.getByText(/Stop marketing emails from this restaurant/)).toBeVisible();
  await expectAccessible(page);

  // Opening the link (as a mail scanner would) changed nothing: the page still asks.
  await page.reload();
  await expect(page.getByRole("button", { name: "Unsubscribe from marketing emails" })).toBeVisible();

  await page.getByRole("button", { name: "Unsubscribe from marketing emails" }).click();
  await expect(page.getByRole("heading", { name: "You are unsubscribed" })).toBeVisible();
  await expect(page.getByText(/no longer get marketing emails/)).toBeVisible();
  await expectAccessible(page);

  await page.goto("/unsubscribe/not-a-real-token");
  await expect(page.getByRole("heading", { name: "This link no longer works" })).toBeVisible();
  await context.close();
});

// --- FOH-06 ---------------------------------------------------------------------------------------

async function registerPosTablet(browser: Browser): Promise<{ context: BrowserContext; pos: Page; qrPath: string }> {
  const desk = await browser.newContext();
  const page = await desk.newPage();
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  const locationId = /\/m\/([0-9a-f-]+)/.exec(page.url())?.[1] ?? "";
  expect(locationId).not.toBe("");

  // The printed QR code for table P3 encodes this path; staff get it from the signed-in API.
  const qr = await page.request.get(`/api/v1/locations/${locationId}/public/qr`);
  expect(qr.ok()).toBeTruthy();
  const rows = (await qr.json()) as { table_name: string; path: string }[];
  const qrPath = rows.find((r) => r.table_name === "P3")?.path ?? "";
  expect(qrPath).toMatch(/^\/t\//);

  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Devices" }).click();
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
  await pos.getByLabel("Device name").fill("E2E guest-orders POS");
  await pos.getByRole("button", { name: "Register tablet" }).click();
  await expect(pos.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
  for (const digit of "5000") await pos.getByRole("button", { name: `Digit ${digit}` }).click();
  await expect(pos.getByRole("heading", { name: "Tables", level: 1 })).toBeVisible();
  return { context, pos, qrPath };
}

test("FOH-06: a guest orders from the table QR, staff confirm or decline at the POS, and the guest pays their share", async ({
  browser,
}) => {
  test.setTimeout(180_000); // registers a tablet, then waits on the guest page and POS polling
  const { context: posContext, pos, qrPath } = await registerPosTablet(browser);

  // Before the table is open the guest can read the menu but not send an order.
  const { context: guestContext, page: guest } = await guestPage(browser);
  await guest.goto(qrPath);
  await expect(guest.getByRole("heading", { level: 1, name: /Table P3/ })).toBeVisible(FIRST_VISIT);
  await expect(guest.getByText(/Your table is not open yet/)).toBeVisible();
  await expect(guest.getByRole("heading", { name: "Mains" })).toBeVisible();

  // A server seats the table and opens the tab.
  await pos.getByRole("button", { name: /^Table P3,/ }).click();
  await pos.getByRole("dialog", { name: "Table P3" }).getByRole("button", { name: "Seat and start order" }).click();
  await expect(
    pos.getByRole("complementary", { name: /^Check for/ }).getByRole("heading", { name: "Table P3" }),
  ).toBeVisible();
  await pos.getByRole("navigation", { name: "Menu categories" }).getByRole("button", { name: "Tables" }).click();
  await expect(pos.getByRole("heading", { name: "Tables", level: 1 })).toBeVisible();

  // The guest's page notices the table is now open.
  await expect(guest.getByText(/Your table is not open yet/)).toBeHidden({ timeout: 25_000 });
  await expectAccessible(guest);

  // Allergen filter: milk is hidden by the server, other dishes stay.
  await guest.getByText("Allergies and diets").click();
  await expect(guest.getByText("Tomato soup")).toBeVisible();
  await guest.getByRole("checkbox", { name: "Milk" }).check();
  await expect(guest.getByText("Tomato soup")).toBeHidden();
  await expect(guest.getByText("Fish & chips")).toBeVisible();
  await expectAccessible(guest);
  await guest.getByRole("checkbox", { name: "Milk" }).uncheck();

  // Add a dish with an allergy note, review, send.
  await guest.getByRole("button", { name: "Add Fish & chips" }).click();
  const sheet = guest.getByRole("dialog", { name: "Fish & chips" });
  await sheet.getByLabel("Allergy or dietary note").fill("Severe nut allergy");
  await expectAccessible(guest);
  await sheet.getByRole("button", { name: /^Add to order/ }).click();
  await guest.getByRole("button", { name: /^View order, 1 item/ }).click();
  const cart = guest.getByRole("dialog", { name: "Your order" });
  await expect(cart.getByText("Allergy: Severe nut allergy")).toBeVisible();
  await expectAccessible(guest);
  await cart.getByRole("button", { name: "Send order" }).click();
  await expect(guest.getByText("Waiting for your server")).toBeVisible();

  // Staff see it with the allergy flagged, and confirm it.
  await expect(pos.getByRole("button", { name: /^Guest orders/ }).getByText("1")).toBeVisible({ timeout: 15_000 });
  await pos.getByRole("button", { name: /^Guest orders/ }).click();
  const staff = pos.getByRole("dialog", { name: "Guest orders" });
  await expect(staff.getByText("Table P3")).toBeVisible();
  await expect(staff.getByText("1 × Fish & chips")).toBeVisible();
  await expect(staff.getByText("Allergy: Severe nut allergy")).toBeVisible();
  await expectAccessible(pos);
  await staff.getByRole("button", { name: "Confirm order for P3" }).click();
  await expect(staff.getByText("No guest orders waiting")).toBeVisible();
  await staff.getByRole("button", { name: "Close" }).last().click();
  await expect(guest.getByText("Sent to the kitchen")).toBeVisible({ timeout: 15_000 });

  // A second order the server declines.
  await guest.getByRole("button", { name: "Add Hummus & flatbread" }).click();
  await guest
    .getByRole("dialog", { name: "Hummus & flatbread" })
    .getByRole("button", { name: /^Add to order/ })
    .click();
  await guest.getByRole("button", { name: /^View order/ }).click();
  await guest.getByRole("dialog", { name: "Your order" }).getByRole("button", { name: "Send order" }).click();
  await pos.getByRole("button", { name: /^Guest orders/ }).click();
  await pos
    .getByRole("dialog", { name: "Guest orders" })
    .getByRole("button", { name: "Decline order for P3" })
    .click({ timeout: 15_000 });
  await expect(pos.getByRole("dialog", { name: "Guest orders" }).getByText("No guest orders waiting")).toBeVisible();
  await expect(guest.getByText("Your order was not accepted")).toBeVisible({ timeout: 15_000 });
  await pos.getByRole("dialog", { name: "Guest orders" }).getByRole("button", { name: "Close" }).last().click();

  // The bill shows the confirmed dish; the guest chooses an even share and a tip.
  await guest.getByRole("radio", { name: "Your bill" }).click();
  await expect(guest.getByRole("heading", { name: /^Bill #/ })).toBeVisible();
  await expect(guest.getByText("1 × Fish & chips")).toBeVisible();
  await expect(guest.getByText("Hummus & flatbread")).toHaveCount(0);
  await guest.getByRole("radio", { name: "Split evenly" }).click();
  await expect(guest.getByText(/^Your share:/)).toBeVisible();
  await guest.getByRole("radio", { name: "20%" }).click();
  await expectAccessible(guest);
  await guest.getByRole("button", { name: /^Continue to pay/ }).click();

  // The demo gateway has no card form; the card is confirmed with the button. Nothing completes the
  // fake intent from a browser, so the server reports the payment as not finished and the page says so.
  await expect(guest.getByText(/no card is charged/i)).toBeVisible();
  await expectAccessible(guest);
  await guest.getByRole("button", { name: /^Pay \$/ }).click();
  await expect(guest.getByText("The payment is not finished yet")).toBeVisible();

  await guestContext.close();
  await posContext.close();
});
