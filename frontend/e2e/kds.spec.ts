import { expect, test, type APIRequestContext, type Browser, type Page } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

/**
 * Kitchen side of J-01 (KDS-01..06): a server sends a table's items; the grill KDS shows the
 * ticket with the allergy band, the cook acknowledges it, bumps, recalls; expo sees the whole
 * send; the kitchen 86s an item, checks off prep and logs waste.
 */

const TABLET = { viewport: { width: 1280, height: 800 } };

/** A signed-in API client for a demo user (separate browser context = separate session). */
async function apiAs(browser: Browser, who: string) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await signIn(page, who);
  await expect(page).not.toHaveURL(/\/login/);
  const request = page.request;
  await request.get("/api/v1/auth/csrf");
  const csrf = (await context.cookies()).find((c) => c.name === "csrftoken")?.value ?? "";
  let n = 0;
  const write = async (method: "POST" | "PUT" | "PATCH", url: string, data: unknown) => {
    n += 1;
    const response = await request.fetch(url, {
      method,
      data,
      headers: { "X-CSRFToken": csrf, "Idempotency-Key": `e2e-${who}-${Date.now()}-${n}` },
    });
    expect(response.ok(), `${method} ${url}: ${await response.text()}`).toBeTruthy();
    return response.json();
  };
  return { context, request, write };
}

async function get<T>(request: APIRequestContext, url: string): Promise<T> {
  const response = await request.get(url);
  expect(response.ok(), `GET ${url}`).toBeTruthy();
  return (await response.json()) as T;
}

interface Named {
  id: string;
  name: string;
}

/** Wait until the tablet's offline outbox has sent everything (the status-strip chip is gone). */
async function synced(page: Page) {
  await expect(page.getByRole("button", { name: /syncing|attention/ })).toHaveCount(0, { timeout: 10_000 });
}

async function registerKds(page: Page, code: string) {
  await page.goto("/kds");
  await expect(page.getByRole("heading", { name: "Register this tablet" })).toBeVisible();
  await page.getByLabel("Registration code").fill(code);
  await page.getByLabel("Device name").fill("Grill KDS");
  await page.getByRole("button", { name: "Register tablet" }).click();
}

test("J-01 kitchen: ticket arrives, allergy acknowledged, bump, recall, expo, 86, prep and waste", async ({
  browser,
}) => {
  test.setTimeout(120_000);

  // --- Set-up through the API: the GM issues a KDS code and adds a prep line. ---------------
  const gm = await apiAs(browser, "gm");
  const [access] = await get<{ location: { id: string; name: string } }[]>(gm.request, "/api/v1/locations");
  const locationId = access!.location.id;
  const L = `/api/v1/locations/${locationId}`;
  const { code } = (await gm.write("POST", `${L}/devices/codes`, { kind: "kds" })) as { code: string };

  // --- The KDS tablet: register, pick the grill station. -----------------------------------
  const kdsContext = await browser.newContext(TABLET);
  const kds = await kdsContext.newPage();
  await registerKds(kds, code);
  await expect(kds.getByRole("heading", { name: "Choose this screen's station" })).toBeVisible();
  await expectAccessible(kds);
  await kds.getByRole("button", { name: /^Grill/ }).click();
  await expect(kds.getByRole("heading", { level: 1, name: "Grill" })).toBeVisible();
  await expect(kds.getByRole("heading", { name: "No open tickets" })).toBeVisible();
  await expectAccessible(kds);

  // --- The server opens table 12 and sends: burger (seat 1) and a ribeye with an allergy. ----
  const server = await apiAs(browser, "server");
  const items = await get<Named[]>(server.request, `${L}/menu/items`);
  const groups = await get<(Named & { options: Named[] })[]>(server.request, `${L}/menu/modifier-groups`);
  const item = (name: string) => items.find((i) => i.name === name)!.id;
  const option = (group: string, name: string) =>
    groups.find((g) => g.name === group)!.options.find((o) => o.name === name)!.id;
  const check = (await server.write("POST", `${L}/checks`, { mode: "table", table_label: "12", covers: 4 })) as {
    id: string;
    business_day: string;
  };
  await server.write("POST", `${L}/checks/${check.id}/items`, {
    send: true,
    items: [
      {
        item_id: item("Bistro burger"),
        seat: 1,
        modifiers: [{ option_id: option("Temperature", "Medium rare") }, { option_id: option("Extras", "No onions") }],
      },
      {
        item_id: item("Ribeye steak"),
        seat: 3,
        allergy: "Peanuts",
        notes: "Sauce on the side",
        modifiers: [{ option_id: option("Temperature", "Medium") }, { option_id: option("Side", "Fries") }],
      },
      { item_id: item("Fish & chips"), seat: 2 },
    ],
  });

  // KDS-02: the ticket appears live (realtime, or the fallback poll) with all its details.
  const ticket = kds.getByRole("article", { name: "Table 12" });
  await expect(ticket).toBeVisible({ timeout: 10_000 });
  await expect(ticket.getByText("Sofia")).toBeVisible();
  await expect(ticket.getByText("No onions")).toBeVisible();
  await expect(ticket.getByText("Note: Sauce on the side")).toBeVisible();
  await expect(ticket.getByRole("heading", { name: "Mains" })).toBeVisible();
  await expect(ticket).toHaveAttribute("data-aging", "fresh");
  await expect(ticket.getByText("On time")).toBeVisible();
  // Fish & chips routes to the fry station, not here.
  await expect(ticket.getByText("Fish & chips")).toHaveCount(0);
  await expect(kds.getByTestId("kds-open-count")).toHaveText("1 open ticket");
  await expectAccessible(kds);

  // KDS-05: all-day counts.
  await kds.getByRole("button", { name: "All day" }).click();
  const allDay = kds.getByTestId("kds-all-day");
  await expect(allDay.getByRole("listitem")).toHaveCount(2);
  await expect(allDay.getByRole("listitem").filter({ hasText: "Ribeye steak" })).toContainText("1");

  // KDS-04: the allergy blocks the bump until acknowledged.
  await ticket.getByRole("button", { name: "Bump ticket Table 12" }).click();
  await expect(kds.getByText("Acknowledge the allergy on Ribeye steak first.").first()).toBeVisible();
  await expect(ticket).toBeVisible();
  await ticket.getByRole("button", { name: /Allergy: Peanuts/ }).click();
  await expect(ticket.getByRole("button", { name: /Allergy: Peanuts/ })).toHaveCount(0);
  await expect(ticket.getByText("Allergy: Peanuts")).toBeVisible();

  // KDS-05: bump one item, then the whole ticket.
  await ticket.getByRole("button", { name: "Bump 1× Bistro burger, seat 1" }).click();
  await expect(ticket.getByRole("button", { name: "1× Bistro burger, seat 1" })).toBeDisabled();
  await ticket.getByRole("button", { name: "Bump ticket Table 12" }).click();
  await expect(ticket).toHaveCount(0);
  await expect(kds.getByRole("heading", { name: "No open tickets" })).toBeVisible();
  await synced(kds);

  // KDS-05: recall the last bumped ticket.
  await kds.getByRole("button", { name: "Recall last" }).click();
  await expect(ticket).toBeVisible({ timeout: 10_000 });
  await expect(ticket.getByText("Recalled")).toBeVisible();
  await ticket.getByRole("button", { name: "Bump ticket Table 12" }).click();
  await expect(ticket).toHaveCount(0);
  await synced(kds);

  // KDS-01: the station is remembered on this device.
  await kds.reload();
  await expect(kds.getByRole("heading", { level: 1, name: "Grill" })).toBeVisible();

  // Expo sees the whole send, with what the stations have made marked ready.
  await kds.getByRole("button", { name: "Change station" }).click();
  await kds.getByRole("button", { name: /^Expo/ }).click();
  const expoTicket = kds.getByRole("article", { name: "Table 12" });
  await expect(expoTicket).toBeVisible();
  await expect(expoTicket.getByText("Fish & chips")).toBeVisible();
  await expect(expoTicket.getByText("2 of 3 ready")).toBeVisible();
  await expectAccessible(kds);

  // 86 an item from the kitchen; the POS-facing 86 list reflects it.
  await kds.getByRole("button", { name: "86 items" }).click();
  const sheet = kds.getByRole("dialog", { name: "86 items" });
  await sheet.getByLabel("Search the menu").fill("Sorbet");
  await sheet.getByRole("button", { name: "86 Sorbet" }).click();
  await expect(sheet.getByRole("button", { name: "Bring back Sorbet" })).toBeVisible();
  await expectAccessible(kds);
  await expect
    .poll(async () =>
      (await get<{ item_name: string }[]>(server.request, `${L}/menu/eighty-six`)).map((e) => e.item_name),
    )
    .toContain("Sorbet");
  await sheet.getByRole("button", { name: "Close" }).click();

  // KDS-06: prep list check-off and waste log.
  const ingredients = await get<Named[]>(gm.request, `${L}/inventory/ingredients`);
  await gm.write("POST", `${L}/inventory/prep-tasks`, {
    business_day: check.business_day,
    ingredient_id: ingredients[0]!.id,
    quantity: "2",
    note: "For dinner",
  });
  await kds.getByRole("button", { name: "Prep & waste" }).click();
  const prepLine = kds.getByRole("checkbox", { name: new RegExp(ingredients[0]!.name) });
  await expect(prepLine).toBeVisible();
  await expect(prepLine).toHaveAttribute("aria-checked", "false");
  await expectAccessible(kds);
  await prepLine.click();
  await expect(prepLine).toHaveAttribute("aria-checked", "true");

  await kds.getByLabel("Search items").fill("Fish");
  await kds.getByRole("radio", { name: /Fish & chips/ }).check();
  await kds.getByLabel("Quantity").fill("0");
  await kds.getByRole("button", { name: "Log waste" }).click();
  await expect(kds.getByText("Enter a quantity above zero, up to 4 decimal places.")).toBeVisible();
  await kds.getByLabel("Quantity").fill("1");
  await kds.getByRole("radio", { name: "Dropped" }).check();
  await kds.getByRole("button", { name: "Log waste" }).click();
  await synced(kds);
  // A device-only KDS lists what it logged once the server has accepted it (with its cost).
  const logged = kds.getByTestId("kds-waste-recent").getByRole("listitem");
  await expect(logged).toHaveCount(1, { timeout: 10_000 });
  await expect(logged).toContainText("1 × Fish & chips — Dropped");
  await expect(logged).not.toContainText("Syncing");
  const waste = await get<{ name: string; reason: string }[]>(gm.request, `${L}/inventory/waste`);
  expect(waste.some((w) => w.name === "Fish & chips" && w.reason === "dropped")).toBeTruthy();
  const prep = await get<{ done_at: string | null }[]>(
    gm.request,
    `${L}/inventory/prep-tasks?day=${check.business_day}`,
  );
  expect(prep[0]!.done_at).not.toBeNull();

  await Promise.all([kdsContext.close(), gm.context.close(), server.context.close()]);
});
