import { expect, test } from "@playwright/test";

import { apiAs, downtownId, expectAccessible, signIn } from "./helpers";
import { assistantShiftDraft } from "./support";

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
  await expect(log.getByText(/offline demo mode/)).toBeVisible({ timeout: 30_000 });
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

/** A Monday far enough out that no other spec schedules on it. */
function mondayWeeksAhead(weeks: number): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + weeks * 7 + ((8 - d.getUTCDay()) % 7 || 7));
  return d.toISOString().slice(0, 10);
}

/**
 * J-11 (PRD section 4): the assistant drafts an action, the manager reviews it and approves it, and the
 * owning service (staff scheduling) performs it as the approver. Until then nothing in the schedule
 * changes, and a dismissed draft never changes it at all.
 */
test("J-11: the assistant drafts a shift, the manager approves it, and the schedule changes as the approver", async ({
  browser,
}) => {
  test.setTimeout(120_000);
  const day = mondayWeeksAhead(9);
  const dismissedDay = mondayWeeksAhead(10);

  const gm = await apiAs(browser, "gm");
  const locationId = await downtownId(gm);
  const shiftsOn = async (monday: string) =>
    (await gm.get<{ shifts: { id: string }[] }>(`/api/v1/locations/${locationId}/staff/schedule?week=${monday}`))
      .shifts;
  const auditFor = async (action: string, objectId: string) =>
    (
      await gm.get<{ results: { actor_id: number | null }[] }>(
        `/api/v1/locations/${locationId}/audit?action=${action}&object_id=${objectId}`,
      )
    ).results;
  expect(await shiftsOn(day)).toHaveLength(0);
  expect(await shiftsOn(dismissedDay)).toHaveLength(0);

  const page = await gm.context.newPage();
  try {
    await page.goto("/locations");
    await page.getByRole("link", { name: /Demo Bistro Downtown/ }).click();
    await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Assistant" }).click();
    await expect(page.getByRole("heading", { name: "ORION Assistant", level: 1 })).toBeVisible();
    await page.getByRole("button", { name: "New chat" }).click();

    // Ask for a change. The assistant answers with a draft, not a change.
    await page.getByLabel("Ask a question").fill(`Draft a server shift on ${day} for the dinner rush`);
    await page.getByRole("button", { name: "Send" }).click();
    const log = page.getByRole("log", { name: "Messages" });
    await expect(log.getByText(/waiting for your approval/)).toBeVisible({ timeout: 30_000 });
    await expect(log.getByText("Read: drafted shift change")).toBeVisible();
    const draft = page.getByRole("article", { name: /^Draft: Add a shift/ });
    await expect(draft).toBeVisible();
    await expect(draft.getByText("Waiting for approval")).toBeVisible();
    await expect(draft.getByText(/Nothing has changed yet/)).toBeVisible();
    await expectAccessible(page);

    // Nothing was written by the assistant: the draft is a recommendation and the schedule is untouched.
    const proposed = assistantShiftDraft(day);
    expect(proposed).toMatchObject({ status: "open", source: "assistant", kind: "assistant.shift_change" });
    expect(proposed.decidedBy).toBeNull();
    expect(proposed.shiftId).toBeNull();
    expect(await shiftsOn(day)).toHaveLength(0);

    // The manager reviews it and approves.
    await draft.getByRole("button", { name: "Approve" }).click();
    await expect(draft.getByText("Approved", { exact: true })).toBeVisible();
    await expect(draft.getByRole("link", { name: "Open schedule" })).toBeVisible();
    await expect(draft.getByRole("button", { name: "Approve" })).toHaveCount(0);

    // The staff service made the shift, as the approver; the draft records who decided and what happened.
    const approved = assistantShiftDraft(day);
    expect(approved.status).toBe("approved");
    expect(approved.shiftId).not.toBeNull();
    expect(approved.decidedBy).not.toBeNull();
    expect(approved.shiftCreatedBy).toBe(approved.decidedBy);
    expect(approved.requestedBy).toBe(approved.decidedBy);
    expect((await shiftsOn(day)).map((x) => x.id)).toEqual([approved.shiftId]);

    // Both steps are in the audit log under the same recommendation: drafted, then approved by a person.
    const alerts = await gm.get<{ results: { id: string; payload: { starts_at?: string } }[] }>(
      `/api/v1/locations/${locationId}/alerts?status=all`,
    );
    const recId = alerts.results.find((r) => r.payload.starts_at?.startsWith(day))?.id ?? "";
    expect(recId).not.toBe("");
    expect(await auditFor("assistant.draft_created", recId)).toHaveLength(1);
    const decided = await auditFor("intelligence.approved", recId);
    expect(decided).toHaveLength(1);
    expect(decided[0]!.actor_id).toBe(approved.decidedBy);

    // The audit log screen shows the approval.
    await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Audit log" }).click();
    await page.getByLabel("Action").fill("intelligence.approved");
    await page.getByLabel("Object ID").fill(recId);
    await page.getByRole("button", { name: "Apply filters" }).click();
    await expect(page.getByRole("row").filter({ hasText: "intelligence.approved" }).first()).toBeVisible();
    await expectAccessible(page);

    // A second draft that the manager dismisses changes nothing.
    await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Assistant" }).click();
    await page.getByRole("button", { name: "New chat" }).click();
    await page.getByLabel("Ask a question").fill(`Draft a server shift on ${dismissedDay} too`);
    await page.getByRole("button", { name: "Send" }).click();
    const second = page.getByRole("article", { name: /^Draft: Add a shift/ });
    await expect(second).toBeVisible({ timeout: 30_000 });
    await second.getByRole("button", { name: "Dismiss" }).click();
    await expect(second.getByText("Dismissed", { exact: true })).toBeVisible();
    expect(assistantShiftDraft(dismissedDay)).toMatchObject({ status: "dismissed", shiftId: null });
    expect(await shiftsOn(dismissedDay)).toHaveLength(0);
  } finally {
    // Leave the schedule as it was found.
    for (const monday of [day, dismissedDay]) {
      for (const shift of await shiftsOn(monday))
        await gm.remove(`/api/v1/locations/${locationId}/staff/shifts/${shift.id}`);
    }
    await gm.context.close();
  }
});
