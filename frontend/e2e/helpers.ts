import { createHmac } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

import AxeBuilder from "@axe-core/playwright";
import { expect, type Browser, type BrowserContext, type Page } from "@playwright/test";

export const DEMO_PASSWORD = "orion-demo-2026";
export const demoEmail = (who: string) => `${who}@demo.orion.local`;

/** Design System §5: zero critical or serious axe violations on every page. */
export async function expectAccessible(page: Page) {
  // Colour transitions in flight would be measured mid-way and flag false contrast failures.
  await page.addStyleTag({ content: "*,*::before,*::after{transition:none!important;animation:none!important}" });
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  expect(serious.map((v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(" | ")})`)).toEqual([]);
}

const B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
const SECRETS_FILE = join(__dirname, ".mfa-secrets.json");
const AUTH_DIR = join(__dirname, ".auth");
export const MFA_USERS = ["gm"];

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

type Secrets = Record<string, { secret: string; lastStep?: number }>;

function loadSecrets(): Secrets {
  return existsSync(SECRETS_FILE) ? JSON.parse(readFileSync(SECRETS_FILE, "utf8")) : {};
}

function saveSecret(who: string, entry: { secret: string; lastStep?: number }) {
  writeFileSync(SECRETS_FILE, JSON.stringify({ ...loadSecrets(), [who]: entry }));
}

const step = (at = Date.now()) => Math.floor(at / 30000);

/** Waits for a TOTP window that has not been used for this user (the backend rejects replayed codes). */
async function freshCode(page: Page, who: string, secret: string): Promise<string> {
  const used = loadSecrets()[who]?.lastStep ?? 0;
  while (step() <= used) await page.waitForTimeout(1000);
  saveSecret(who, { secret, lastStep: step() });
  return totp(secret);
}

const authFile = (who: string) => join(AUTH_DIR, `${who}.json`);

/** After sign-in a user with several locations lands on the picker; open Demo Bistro Downtown. */
async function pickDowntown(page: Page) {
  await page.waitForURL((url) => !url.pathname.startsWith("/login"), { timeout: 15_000 });
  if (new URL(page.url()).pathname === "/locations") {
    await page.getByRole("link", { name: /Demo Bistro Downtown/ }).click();
    await page.waitForURL(/\/(m|me)\/[0-9a-f-]+/);
  }
}

/**
 * The real sign-in through the UI. Owners and GMs owe MFA (PLT-02): enrol on first sign-in, then answer
 * the code challenge. Lands on the Downtown location.
 */
export async function signInWithUi(page: Page, who: string) {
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
    await page.getByLabel("Authenticator code").fill(await freshCode(page, who, secret));
    await page.getByRole("button", { name: "Confirm and finish" }).click();
    await page.getByRole("button", { name: "I have saved them, continue" }).click();
  } else if (await verify.isVisible()) {
    const secret = loadSecrets()[who]?.secret;
    if (!secret) throw new Error(`${who} is already enrolled in MFA but no secret was recorded; re-seed the database`);
    await page.getByLabel("Authenticator code").fill(await freshCode(page, who, secret));
    await page.getByRole("button", { name: "Verify" }).click();
  }
  await pickDowntown(page);
}

/** Signs in once per user per run through the UI and keeps the session (see global-setup.ts). */
export async function primeSession(browser: Browser, baseURL: string, who: string) {
  const context = await browser.newContext({ baseURL });
  await signInWithUi(await context.newPage(), who);
  mkdirSync(AUTH_DIR, { recursive: true });
  await context.storageState({ path: authFile(who) });
  await context.close();
}

/**
 * Signs in as a demo user. MFA users reuse the session established once by global setup, so parallel specs
 * neither re-enrol nor replay TOTP codes; everyone else signs in through the UI.
 */
export async function signIn(page: Page, who: string) {
  if (existsSync(authFile(who))) {
    const state = JSON.parse(readFileSync(authFile(who), "utf8")) as {
      cookies: Parameters<BrowserContext["addCookies"]>[0];
    };
    await page.context().addCookies(state.cookies);
    await page.goto("/locations");
    await pickDowntown(page);
    return;
  }
  await signInWithUi(page, who);
}

/** A signed-in API client for a demo user (own browser context = own session) that sends CSRF and idempotency keys. */
export async function apiAs(browser: Browser, who: string) {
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
  const remove = async (url: string) => {
    n += 1;
    const response = await request.fetch(url, {
      method: "DELETE",
      headers: { "X-CSRFToken": csrf, "Idempotency-Key": `e2e-${who}-${Date.now()}-${n}` },
    });
    expect(response.ok(), `DELETE ${url}: ${await response.text()}`).toBeTruthy();
  };
  const get = async <T>(url: string): Promise<T> => {
    const response = await request.get(url);
    expect(response.ok(), `GET ${url}`).toBeTruthy();
    return (await response.json()) as T;
  };
  return { context, request, write, remove, get };
}

/** The Downtown location id for the signed-in demo user. */
export async function downtownId(api: Awaited<ReturnType<typeof apiAs>>): Promise<string> {
  const rows = await api.get<{ location: { id: string; name: string } }[]>("/api/v1/locations");
  return rows.find((r) => r.location.name === "Demo Bistro Downtown")?.location.id ?? rows[0]!.location.id;
}
