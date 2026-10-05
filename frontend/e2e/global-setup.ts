import { chromium, type FullConfig } from "@playwright/test";

import { MFA_USERS, primeSession } from "./helpers";

/** Each MFA user signs in through the real UI once per run; specs then reuse that session. */
export default async function globalSetup(config: FullConfig) {
  const baseURL = config.projects[0]?.use.baseURL ?? process.env.BASE_URL ?? "http://localhost:3000";
  const browser = await chromium.launch(config.projects[0]?.use.launchOptions);
  try {
    for (const who of MFA_USERS) await primeSession(browser, baseURL, who);
  } finally {
    await browser.close();
  }
}
