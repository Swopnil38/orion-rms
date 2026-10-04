import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

export const DEMO_PASSWORD = "orion-demo-2026";
export const demoEmail = (who: string) => `${who}@demo.orion.local`;

/** Design System §5: zero critical or serious axe violations on every page. */
export async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious.map((v) => `${v.id}: ${v.help} (${v.nodes.length})`)).toEqual([]);
}

export async function signIn(page: Page, who: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(demoEmail(who));
  await page.getByLabel("Password").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
}
