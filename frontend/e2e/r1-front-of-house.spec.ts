import { expect, test, type Browser, type Page } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

/**
 * R1 front of house: J-05 reservation to seating and J-06 walk-in waitlist on the host stand,
 * plus the desk floor plan editor (FOH-01) and guest records (GST-01, GST-06).
 * Mutates demo data: run against a freshly seeded database.
 */

function nav(page: Page, name: string) {
  return page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name }).click();
}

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

test("J-05: a booking made on the desk is checked in and seated at the host stand", async ({ page, browser }) => {
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();

  // Desk: book a table (FOH-03).
  await nav(page, "Reservations");
  await expect(page.getByRole("heading", { name: "Reservations", level: 1 })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "New reservation" }).first().click();
  const sheet = page.getByRole("dialog");
  await sheet.getByLabel("Guest name").fill("Edsger Dijkstra");
  await sheet.getByLabel("Mobile number").fill("+15550100077");
  await sheet.getByRole("button", { name: "One guest more" }).click();
  await sheet.getByLabel("Occasion").fill("birthday");
  await sheet.getByLabel("Notes").fill("Shellfish allergy, window seat");
  await expectAccessible(page);
  await sheet.getByRole("button", { name: "Book", exact: true }).click();
  await expect(sheet).toBeHidden();
  await expect(page.getByRole("cell", { name: /^Edsger Dijkstra/ })).toBeVisible();

  // Host stand: check in and seat the party (J-05).
  const { tablet, host } = await openHostStand(page, browser, "Host stand");
  await expectAccessible(host);
  const upcoming = host.getByRole("tabpanel");
  await expect(upcoming.getByText("Edsger Dijkstra")).toBeVisible();
  await upcoming.getByRole("button", { name: "Check in Edsger Dijkstra" }).click();
  await expect(upcoming.getByText("Arrived", { exact: true })).toBeVisible();
  await upcoming.getByRole("button", { name: "Seat Edsger Dijkstra" }).click();

  const seating = host.getByRole("region", { name: "Seating a party" });
  await expect(seating.getByText("Shellfish allergy, window seat")).toBeVisible();
  await host.getByRole("button", { name: /^Table 5: Available/ }).click();
  await expect(host.getByRole("button", { name: /^Table 5:/ })).toHaveAttribute("aria-pressed", "true");
  await expectAccessible(host);
  await seating.getByRole("button", { name: "Seat at 5" }).click();
  await expect(host.getByRole("button", { name: /^Table 5: Seated, party of 3/ })).toBeVisible();

  // The table state survives a reload (it came from the server, not just the optimistic cache).
  await host.reload();
  await expect(host.getByRole("button", { name: /^Table 5: Seated, party of 3/ })).toBeVisible();
  await host.getByRole("tab", { name: /Seated/ }).click();
  await expect(host.getByRole("tabpanel").getByText(/Table 5 · Edsger Dijkstra/)).toBeVisible();

  // Desk sees the booking as seated.
  await nav(page, "Reservations");
  await expect(page.getByRole("row", { name: /Edsger Dijkstra/ }).getByText("Seated")).toBeVisible();
  await tablet.close();
});

test("J-06: a walk-in waits, gets the table-ready text and is seated", async ({ page, browser }) => {
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  const { tablet, host } = await openHostStand(page, browser, "Host stand 2");

  await host.getByRole("button", { name: "Add to waitlist" }).first().click();
  const sheet = host.getByRole("dialog");
  await sheet.getByLabel("Name").fill("Linus Torvalds");
  await sheet.getByLabel("Mobile number").fill("+15550100042");
  await sheet.getByRole("button", { name: "One guest more" }).click();
  await sheet.getByText("20 min").click();
  await expectAccessible(host);
  await sheet.getByRole("button", { name: "Add to waitlist" }).click();
  await expect(sheet).toBeHidden();

  const panel = host.getByRole("tabpanel");
  await expect(panel.getByText("Linus Torvalds")).toBeVisible();
  await expect(panel.getByText("Quoted 20 min")).toBeVisible();
  await expect(panel.getByText("Syncing")).toBeHidden();
  await expectAccessible(host);

  await panel.getByRole("button", { name: "Notify Linus Torvalds" }).click();
  await expect(panel.getByText(/^Texted/)).toBeVisible();
  await host.reload();
  await host.getByRole("tab", { name: /Waitlist/ }).click();
  await expect(host.getByRole("tabpanel").getByText(/^Texted/)).toBeVisible();

  await host.getByRole("tabpanel").getByRole("button", { name: "Seat Linus Torvalds" }).click();
  await host.getByRole("button", { name: /^Table 6: Available/ }).click();
  await host.getByRole("button", { name: /^Table 7: Available/ }).click();
  await host.getByRole("region", { name: "Seating a party" }).getByRole("button", { name: "Seat at 6 + 7" }).click();
  await expect(host.getByRole("button", { name: /^Table 6: Seated, party of 3/ })).toBeVisible();
  await expect(host.getByRole("button", { name: /^Table 7: Seated, party of 3/ })).toBeVisible();
  await expect(host.getByRole("tabpanel").getByText("Nobody waiting")).toBeVisible();

  // Clear the party: the combined tables need cleaning, then the busser marks one clean.
  await host.getByRole("tab", { name: /Seated/ }).click();
  await host
    .getByRole("tabpanel")
    .getByRole("button", { name: /Clear table 6 \+ 7/ })
    .click();
  await host.getByRole("dialog").getByRole("button", { name: "Clear table" }).click();
  await expect(host.getByRole("button", { name: /^Table 6: Needs cleaning/ })).toBeVisible();
  await host.getByRole("button", { name: /^Table 6: Needs cleaning/ }).click();
  await host.getByRole("dialog").getByRole("button", { name: "Mark clean" }).click();
  await expect(host.getByRole("button", { name: /^Table 6: Available/ })).toBeVisible();
  await tablet.close();
});

test("FOH-01, GST-01, GST-06: floor plan editor and guest records on the desk", async ({ page }) => {
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();

  await nav(page, "Floor plan");
  await expect(page.getByRole("heading", { name: "Floor plan", level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Table 12,/ })).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("button", { name: "Add table" }).click();
  await page.getByLabel("Table name").fill("20");
  const added = page.getByRole("button", { name: /^Table 20,/ });
  const before = (await added.getAttribute("aria-label")) ?? "";
  await added.focus();
  await page.keyboard.press("ArrowRight");
  await expect(added).not.toHaveAttribute("aria-label", before);
  await page.getByRole("button", { name: "Save layout" }).click();
  await expect(page.getByText("Main room saved", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: /^Table 20,/ })).toBeVisible();

  await nav(page, "Guests");
  await expect(page.getByRole("heading", { name: "Guests", level: 1 })).toBeVisible();
  await page.getByLabel("Search guests").fill("Grace");
  await page.getByRole("button", { name: /Grace Hopper/ }).click();
  await expect(page.getByRole("heading", { name: "Visit history" })).toBeVisible();
  await expectAccessible(page);

  // GST-01: record an allergy.
  await page.getByLabel("Allergies", { exact: true }).fill("tree nuts");
  await page.getByLabel("Allergies", { exact: true }).press("Enter");
  await page.getByRole("button", { name: "Save guest" }).click();
  await expect(page.getByText("Allergies: tree nuts", { exact: true })).toBeVisible();

  // GST-06: export, then delete personal data with confirmation.
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download their data" }).click();
  expect((await download).suggestedFilename()).toMatch(/^guest-.*\.json$/);
  await page.getByRole("button", { name: "Delete personal data" }).click();
  const confirm = page.getByRole("dialog");
  await expect(confirm.getByRole("button", { name: "Delete personal data" })).toBeDisabled();
  await confirm.getByLabel("The guest asked for their data to be deleted").check();
  await expectAccessible(page);
  await confirm.getByRole("button", { name: "Delete personal data" }).click();
  await expect(page.getByText("Personal data deleted", { exact: true })).toBeVisible();
  await page.getByLabel("Search guests").fill("Grace");
  await expect(page.getByText("No guest matches that search.")).toBeVisible();
});
