import { createHmac } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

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

const B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
const SECRETS_FILE = join(__dirname, ".mfa-secrets.json");

/** RFC 6238 TOTP (SHA-1, 30s, 6 digits), as an authenticator app computes it. */
export function totp(secret: string, at = Date.now()): string {
  let bits = "";
  for (const ch of secret.replace(/[\s=]/g, "").toUpperCase()) bits += B32.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from((bits.match(/.{8}/g) ?? []).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 30000)));
  const h = createHmac("sha1", key).update(counter).digest();
  const o = h[h.length - 1] & 0xf;
  const n = ((h[o] & 0x7f) << 24) | (h[o + 1] << 16) | (h[o + 2] << 8) | h[o + 3];
  return String(n % 1_000_000).padStart(6, "0");
}

function loadSecrets(): Record<string, string> {
  return existsSync(SECRETS_FILE) ? JSON.parse(readFileSync(SECRETS_FILE, "utf8")) : {};
}

/** Owners and GMs owe MFA (PLT-02): enrol on first sign-in, then answer the code challenge. */
export async function signIn(page: Page, who: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(demoEmail(who));
  await page.getByLabel("Password").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();

  const enroll = page.getByRole("heading", { name: "Set up two-step verification" });
  const verify = page.getByRole("heading", { name: "Two-step verification" });
  await Promise.any([
    enroll.waitFor({ timeout: 15_000 }),
    verify.waitFor({ timeout: 15_000 }),
    page.waitForURL((url) => !url.pathname.startsWith("/login"), { timeout: 15_000 }),
  ]);

  if (await enroll.isVisible()) {
    await page.getByRole("button", { name: "Start setup" }).click();
    const secret = ((await page.locator("code").first().textContent()) ?? "").trim();
    await page.getByLabel("Authenticator code").fill(totp(secret));
    await page.getByRole("button", { name: "Confirm and finish" }).click();
    writeFileSync(SECRETS_FILE, JSON.stringify({ ...loadSecrets(), [who]: secret }));
    await page.getByRole("button", { name: "I have saved them, continue" }).click();
  } else if (await verify.isVisible()) {
    const secret = loadSecrets()[who];
    if (!secret) throw new Error(`${who} is already enrolled in MFA but no secret was recorded; re-seed the database`);
    await page.getByLabel("Authenticator code").fill(totp(secret));
    await page.getByRole("button", { name: "Verify" }).click();
  }
}
