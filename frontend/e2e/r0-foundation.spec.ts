import { expect, test } from "@playwright/test";

import { expectAccessible, signInWithUi } from "./helpers";

/**
 * R0 foundation journey: a GM signs in, registers a tablet as a POS with a one-time code
 * (PLT-04), and a server switches onto that tablet with their PIN (PLT-02).
 */
test("GM registers a POS tablet and a server signs in with a PIN", async ({ page, browser }) => {
  await page.goto("/login");
  await expectAccessible(page);

  await signInWithUi(page, "gm"); // the real MFA sign-in, exercised here on purpose
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: /Demo Bistro Downtown/ })).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Devices" }).click();
  await expect(page.getByRole("heading", { name: "Devices" })).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("button", { name: "Add device" }).first().click();
  await page.getByRole("radio", { name: "POS terminal" }).check();
  await page.getByRole("button", { name: "Create code" }).click();
  const code = (await page.locator(".font-mono.text-display").textContent())?.trim() ?? "";
  expect(code).toMatch(/^[A-Z0-9]{8}$/);
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).last().click();

  // The tablet is a separate browser with no session.
  const tablet = await browser.newContext({ viewport: { width: 1180, height: 820 } });
  const pos = await tablet.newPage();
  await pos.goto("/pos");
  await expect(pos.getByRole("heading", { name: "Register this tablet" })).toBeVisible();
  await expectAccessible(pos);
  await pos.getByLabel("Registration code").fill(code);
  await pos.getByLabel("Device name").fill("Front POS");
  await pos.getByRole("button", { name: "Register tablet" }).click();

  await expect(pos.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
  await expectAccessible(pos);
  for (const digit of "9876") await pos.getByRole("button", { name: `Digit ${digit}` }).click();
  await expect(pos.getByRole("alert").filter({ hasText: "Wrong PIN" })).toBeVisible();

  for (const digit of "5000") await pos.getByRole("button", { name: `Digit ${digit}` }).click();
  await expect(pos.getByRole("heading", { name: "Tables" })).toBeVisible();

  // The GM sees the new tablet in the device list.
  await page.reload();
  await expect(page.getByRole("heading", { name: "Front POS" }).first()).toBeVisible();
  await tablet.close();
});

test("signed-out visitors are sent to sign in", async ({ page }) => {
  await page.goto("/locations");
  await expect(page).toHaveURL(/\/login\?next=%2Flocations/);
});

test("wrong password shows a plain-words error", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("nobody@demo.orion.local");
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Email or password is incorrect." })).toBeVisible();
});
