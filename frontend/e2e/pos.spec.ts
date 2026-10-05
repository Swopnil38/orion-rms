import { expect, test, type Browser, type BrowserContext, type Page } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

/**
 * POS journeys (server side): J-04 open a drawer, J-01 dine-in with modifiers, courses and a card
 * payment with tip, J-03 void a sent item with a manager PIN, and POS-09 offline order + cash.
 * Runs against `make seed` data; the tests share one registered tablet and run in order.
 */

const PINS = { server: "5000", shift: "3000" } as const;

async function registerPosTablet(browser: Browser): Promise<{ context: BrowserContext; pos: Page }> {
  const desk = await browser.newContext();
  const page = await desk.newPage();
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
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
  await pos.getByLabel("Device name").fill("E2E POS");
  await pos.getByRole("button", { name: "Register tablet" }).click();
  await expect(pos.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
  return { context, pos };
}

async function enterPin(scope: Page | ReturnType<Page["getByRole"]>, pin: string) {
  for (const digit of pin) await scope.getByRole("button", { name: `Digit ${digit}` }).click();
}

async function signInWithPin(pos: Page, pin: string) {
  await expect(pos.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
  await enterPin(pos, pin);
  await expect(pos.getByRole("heading", { name: "Tables", level: 1 })).toBeVisible();
}

async function signOut(pos: Page) {
  await pos.getByRole("button", { name: "Sign out" }).click();
  await expect(pos.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
}

const panel = (pos: Page) => pos.getByRole("complementary", { name: /^Check for/ });

async function openTable(pos: Page, name: string, guests: number) {
  await pos.getByRole("button", { name: new RegExp(`^Table ${name},`) }).click();
  const dialog = pos.getByRole("dialog", { name: `Table ${name}` });
  await expect(dialog).toBeVisible();
  const more = dialog.getByRole("button", { name: "More guests" });
  const fewer = dialog.getByRole("button", { name: "Fewer guests" });
  for (let i = 0; i < 4; i++) if (await fewer.isEnabled()) await fewer.click();
  for (let i = 1; i < guests; i++) await more.click();
  await dialog.getByRole("button", { name: "Seat and start order" }).click();
  await expect(panel(pos).getByRole("heading", { name: `Table ${name}` })).toBeVisible();
}

async function pick(pos: Page, category: string, item: string) {
  await pos.getByRole("navigation", { name: "Menu categories" }).getByRole("button", { name: category }).click();
  await pos
    .getByRole("region", { name: "Menu items" })
    .getByRole("button", { name: new RegExp(`^${item.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`) })
    .click();
}

async function seat(pos: Page, n: number) {
  await pos
    .getByRole("radiogroup", { name: "Seat" })
    .getByRole("radio", { name: `Seat ${n}` })
    .click();
}

test.describe.serial("POS", () => {
  let context: BrowserContext;
  let pos: Page;

  test.beforeAll(async ({ browser }) => {
    ({ context, pos } = await registerPosTablet(browser));
  });

  test.afterAll(async () => {
    await context.close();
  });

  test("J-04: a shift manager opens the cash drawer with a counted float", async () => {
    await signInWithPin(pos, PINS.shift);
    await expectAccessible(pos);
    await pos.getByRole("button", { name: "Cash drawer" }).click();
    await expect(pos.getByRole("heading", { name: "Cash drawers" })).toBeVisible();
    const front = pos.getByRole("listitem").filter({ hasText: "Front drawer" });
    await front.getByLabel("Counted float").fill("150.00");
    await front.getByRole("button", { name: "Open drawer" }).click();
    await expect(front.getByText("Cash on this tablet goes in this drawer")).toBeVisible();
    await expectAccessible(pos);
    await pos.getByRole("button", { name: "Back" }).click();
    await signOut(pos);
  });

  test("J-01: server opens a table, rings items with modifiers, fires courses and takes a card with tip", async () => {
    await signInWithPin(pos, PINS.server);
    await openTable(pos, "12", 4);
    await expectAccessible(pos);

    // Seat 1: burger with a required temperature and an optional extra.
    await seat(pos, 1);
    await pick(pos, "Mains", "Bistro burger");
    const sheet = pos.getByRole("dialog", { name: "Bistro burger" });
    await sheet.getByRole("button", { name: "Add to check" }).click();
    await expect(sheet.getByRole("alert").filter({ hasText: "Temperature" })).toBeVisible();
    await sheet.getByRole("radio", { name: "Medium rare" }).click();
    await sheet.getByRole("checkbox", { name: "No onions" }).click();
    await expectAccessible(pos);
    await sheet.getByRole("button", { name: "Add to check" }).click();
    await expect(panel(pos).getByText("Medium rare, No onions")).toBeVisible();

    // Seat 2: a drink in two taps from the category view (POS-01 AC).
    await seat(pos, 2);
    await pick(pos, "Drinks", "Lemonade");

    // Seat 3: starter with an allergy flag.
    await seat(pos, 3);
    await pick(pos, "Starters", "Caesar salad");
    const salad = pos.getByRole("dialog", { name: "Caesar salad" });
    await salad.getByLabel("Allergy").fill("Anchovy allergy");
    await salad.getByRole("button", { name: "Add to check" }).click();
    await expect(panel(pos).getByText("Allergy: Anchovy allergy")).toBeVisible();

    // Hold mains, send the rest, then fire mains.
    const mains = panel(pos).getByRole("region", { name: "Mains" });
    await mains.getByRole("button", { name: "Hold" }).click();
    await pos.getByRole("dialog", { name: "Hold Mains" }).getByRole("button", { name: "Hold", exact: true }).click();
    await expect(mains.getByText("Held").first()).toBeVisible();
    await panel(pos)
      .getByRole("button", { name: /^Send 2 items/ })
      .click();
    await expect(panel(pos).getByRole("button", { name: "Send", exact: true })).toBeDisabled();
    await mains.getByRole("button", { name: "Fire" }).click();
    await expect(mains.getByText("Held")).toHaveCount(0);
    await expect(pos.getByText(/changes? syncing/)).toHaveCount(0);

    // Pay the whole check by card with a 20% tip.
    await panel(pos).getByRole("button", { name: "Pay" }).click();
    await expect(pos.getByRole("heading", { name: "Payment", level: 2 })).toBeVisible();
    await pos.getByRole("radio", { name: /^20% ·/ }).click();
    await pos.getByRole("radio", { name: "Card" }).click();
    await pos.getByLabel("Card reader").fill("tmr_e2e_reader");
    await pos.getByRole("button", { name: "Use reader" }).click();
    await expectAccessible(pos);
    await pos.getByRole("button", { name: /^Charge / }).click();
    await expect(pos.getByText("Paid in full")).toBeVisible();
    await expect(pos.getByRole("listitem").filter({ hasText: "Paid" }).first()).toBeVisible();
    await pos.getByRole("button", { name: "Close check" }).click();
    await expect(pos.getByRole("heading", { name: "Table 12", level: 1 })).toBeVisible();
    await expect(pos.getByText("Closed and paid")).toBeVisible();
    await expectAccessible(pos);

    // Structured receipt.
    await pos.getByRole("button", { name: "Receipt" }).click();
    const receipt = pos.getByRole("dialog", { name: "Receipt" });
    await expect(receipt.getByText("1× Bistro burger")).toBeVisible();
    await expect(receipt.getByText(/^Paid by /)).toBeVisible();
    await receipt.getByRole("button", { name: "Close" }).first().click();
    await pos.getByRole("button", { name: "Done" }).click();
    await expect(pos.getByRole("heading", { name: "Tables", level: 1 })).toBeVisible();
  });

  test("J-03: voiding a sent item needs a reason and a manager PIN", async () => {
    await openTable(pos, "10", 2);
    await pick(pos, "Drinks", "Espresso");
    await panel(pos)
      .getByRole("button", { name: /^Send 1 item/ })
      .click();
    await expect(pos.getByText(/changes? syncing/)).toHaveCount(0);

    await panel(pos)
      .getByRole("button", { name: /Espresso/ })
      .click();
    const line = pos.getByRole("dialog", { name: "1× Espresso" });
    await line.getByRole("button", { name: "Void 1× Espresso" }).click();
    await expect(line.getByRole("alert").filter({ hasText: "Pick a reason first." })).toBeVisible();
    await line.getByRole("radio", { name: "Kitchen error" }).click();
    await line.getByRole("button", { name: "Void 1× Espresso" }).click();

    const approval = pos.getByRole("dialog", { name: "Manager approval" });
    await expect(approval).toBeVisible();
    await expect(approval.getByText("Void 1× Espresso on table 10")).toBeVisible();
    await expectAccessible(pos);
    await enterPin(approval, PINS.shift);
    await expect(pos.getByText("Espresso voided", { exact: true })).toBeVisible();
    await expect(panel(pos).getByText("Voided")).toBeVisible();
    await pos.getByRole("navigation", { name: "Menu categories" }).getByRole("button", { name: "Tables" }).click();
  });

  test("POS-09: an order and cash payment taken offline sync exactly once", async () => {
    await expect(pos.getByRole("heading", { name: "Tables", level: 1 })).toBeVisible();
    await context.setOffline(true);
    await expect(pos.getByText("Offline — orders are saved")).toBeVisible();

    await openTable(pos, "8", 2);
    await seat(pos, 1);
    await pick(pos, "Mains", "Fish & chips");
    await seat(pos, 2);
    await pick(pos, "Drinks", "Lemonade");
    await expect(panel(pos).getByText("Estimated on this tablet until it syncs.")).toBeVisible();
    await panel(pos)
      .getByRole("button", { name: /^Send 2 items/ })
      .click();
    await panel(pos).getByRole("button", { name: "Pay" }).click();
    await expect(pos.getByText("Card payments need a connection.", { exact: false })).toHaveCount(0);
    await pos.getByRole("radio", { name: "Cash" }).click();
    await pos.getByRole("button", { name: /^Take .* cash$/ }).click();
    await expect(pos.getByText("Paid in full")).toBeVisible();
    await pos.getByRole("button", { name: "Close check" }).click();
    await expect(pos.getByText("Closed and paid")).toBeVisible();
    await expect(pos.getByText(/changes syncing/)).toBeVisible();
    await expectAccessible(pos);

    await context.setOffline(false);
    await expect(pos.getByText(/changes? syncing/)).toHaveCount(0, { timeout: 30_000 });

    // The server has exactly one closed check for table 8, fully paid by one cash payment.
    const device = await (await pos.request.get("/api/v1/devices/current")).json();
    const loc = device.location.id as string;
    const closed = (await (await pos.request.get(`/api/v1/locations/${loc}/checks?status=closed`)).json()) as {
      id: string;
      table_label: string;
      total: { amount: number };
      paid_total: { amount: number };
    }[];
    const eight = closed.filter((c) => c.table_label === "8");
    expect(eight).toHaveLength(1);
    expect(eight[0]!.paid_total.amount).toBe(eight[0]!.total.amount);
    const detail = await (await pos.request.get(`/api/v1/locations/${loc}/checks/${eight[0]!.id}`)).json();
    expect(detail.items.filter((i: { status: string }) => i.status === "sent")).toHaveLength(2);
    const payments = await (await pos.request.get(`/api/v1/locations/${loc}/checks/${eight[0]!.id}/payments`)).json();
    expect(payments.payments).toHaveLength(1);
    expect(payments.payments[0].tender).toBe("cash");
  });
});
