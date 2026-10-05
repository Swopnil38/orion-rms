import { expect, test } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

/**
 * AI-ASSIST-01: the ORION Assistant chat. Without an API key the backend uses the fake LLM, which
 * answers every question with its offline demo text; the seeded demo conversation carries a real
 * logged lookup, so the data chip is visible too.
 */

test("AI-ASSIST-01: a manager asks the assistant, sees what it read, and gets a plain answer", async ({ page }) => {
  await signIn(page, "gm");
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Assistant" }).click();
  await expect(page.getByRole("heading", { name: "ORION Assistant", level: 1 })).toBeVisible();
  await expectAccessible(page);

  // The seeded conversation shows which data was read.
  await page
    .getByRole("navigation", { name: "Conversations" })
    .getByRole("button", { name: /running low/ })
    .click();
  await expect(page.getByRole("log", { name: "Messages" }).getByText(/Read: stock levels/)).toBeVisible();

  // A new question streams (or falls back to JSON) and the answer appears; the question is kept in the log.
  await page.getByRole("button", { name: "New chat" }).click();
  const question = `How were sales yesterday? ${Date.now()}`;
  await page.getByLabel("Ask a question").fill(question);
  await page.getByRole("button", { name: "Send" }).click();
  const log = page.getByRole("log", { name: "Messages" });
  await expect(log.getByText(question)).toBeVisible();
  await expect(log.getByText(/offline demo mode/)).toBeVisible();
  await expect(page.getByLabel("Ask a question")).toHaveValue("");
  await expect(
    page.getByRole("navigation", { name: "Conversations" }).getByRole("button", { name: /How were sales/ }),
  ).toBeVisible();
  await expectAccessible(page);
});

test("AI-ASSIST-01: the assistant is hidden from roles without assistant.use", async ({ page }) => {
  await signIn(page, "server");
  // A server's home is the staff app; the desk shell (and its Assistant link) is not offered.
  await expect(page.getByRole("link", { name: "Assistant" })).toHaveCount(0);
  const location = /\/(?:m|me)\/([0-9a-f-]+)/.exec(page.url());
  await page.goto(`/m/${location![1]}/assistant`);
  await expect(page.getByRole("heading", { name: "ORION Assistant", level: 1 })).toHaveCount(0);
});

test("PLT-02: the security page shows two-step verification status", async ({ page }) => {
  await signIn(page, "gm");
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Security" }).click();
  await expect(page.getByRole("heading", { name: "Security", level: 1 })).toBeVisible();
  await expect(page.getByText("On", { exact: true })).toBeVisible();
  await expect(page.getByText("Recovery codes left")).toBeVisible();
  await expectAccessible(page);
});
