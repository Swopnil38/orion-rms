import { expect as baseExpect, test, type BrowserContext, type Page } from "@playwright/test";

import { backendShell } from "./support";
import { apiAs, downtownId, expectAccessible, signIn } from "./helpers";

// Next compiles pages on first visit in dev; give those first renders room.
const expect = baseExpect.configure({ timeout: 20_000 });

/**
 * INT-04 / POS-07 in the browser: a manager sets up printers and sees the queue, and the POS and
 * KDS print a receipt and a chit through the offline outbox. No bridge runs here: the journey
 * checks what ORION queued; the bridge protocol is covered by the backend tests.
 */

const nav = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name, exact: true });
const settingsTab = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Settings sections" }).getByRole("link", { name, exact: true });

const PIN_SHIFT = "3000";

async function enterPin(page: Page, pin: string) {
  for (const digit of pin) await page.getByRole("button", { name: `Digit ${digit}` }).click();
}

test.describe("INT-04 print bridge screens", () => {
  test.describe.configure({ mode: "serial" });
  let gmContext: BrowserContext;
  let gm: Page;
  const stamp = Date.now();
  const printerName = `E2E Front ${stamp}`;

  test.beforeAll(async ({ browser }) => {
    gmContext = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
    gm = await gmContext.newPage();
    await signIn(gm, "gm");
  });

  test.afterAll(async ({ browser }) => {
    await gmContext.close();
    // The cash drawer is shared tablet state: leave it closed so a later spec (POS-04) that expects no
    // open drawer does not depend on file order.
    const api = await apiAs(browser, "gm");
    const location = await downtownId(api);
    const sessions = await api.get<{ id: string; status: string }[]>(`/api/v1/locations/${location}/drawer-sessions`);
    for (const session of sessions.filter((row) => row.status === "open")) {
      await api.write("POST", `/api/v1/locations/${location}/drawer-sessions/${session.id}/close`, {
        counted_cash: 15000,
      });
    }
    await api.context.close();
  });

  test("INT-04: the manager adds a printer, sees the bridge token once, edits it, rotates the token and sends a test page", async () => {
    await nav(gm, "Settings").click();
    await settingsTab(gm, "Printers").click();
    await expect(gm.getByRole("heading", { name: "Printers", level: 2, exact: true })).toBeVisible();
    await expectAccessible(gm);

    // Validation first, then a real printer that kicks the drawer.
    await gm.getByRole("button", { name: "New printer" }).first().click();
    const sheet = gm.getByRole("dialog", { name: "New printer" });
    await sheet.getByRole("button", { name: "Add printer" }).click();
    await expect(sheet.getByText("Give the printer a name.")).toBeVisible();
    await sheet.getByLabel("Name").fill(printerName);
    await sheet.getByRole("checkbox", { name: /Open the cash drawer/ }).check();
    await expectAccessible(gm);
    await sheet.getByRole("button", { name: "Add printer" }).click();

    // The bridge token is shown once, in a dialog that must be closed on purpose.
    const issued = gm.getByRole("dialog", { name: `Bridge token for ${printerName}` });
    const token = await issued.getByLabel("Bridge token").inputValue();
    expect(token).toMatch(/^ob_[A-Za-z0-9]+_/);
    await expectAccessible(gm);
    await issued.getByRole("button", { name: "I have saved it" }).click();
    await expect(issued).toHaveCount(0);
    const table = gm.getByRole("table", { name: "Printers" });
    const row = table.getByRole("row").filter({ hasText: printerName });
    await expect(row).toContainText("Opens cash drawer");
    await expect(row).toContainText("Not connected yet");
    await expect(gm.getByText(token)).toHaveCount(0);

    // Edit: turn the drawer kick off.
    await row.getByRole("button", { name: `Edit ${printerName}` }).click();
    const edit = gm.getByRole("dialog", { name: printerName });
    await edit.getByRole("checkbox", { name: /Open the cash drawer/ }).uncheck();
    await edit.getByRole("button", { name: "Save" }).click();
    await expect(edit).toHaveCount(0);
    await expect(row).not.toContainText("Opens cash drawer");

    // Rotate: asks first, then shows a different token once.
    await row.getByRole("button", { name: `Issue a new bridge token for ${printerName}` }).click();
    await gm
      .getByRole("dialog", { name: `Issue a new token for ${printerName}?` })
      .getByRole("button", { name: "Issue new token" })
      .click();
    const rotated = gm.getByRole("dialog", { name: `New bridge token for ${printerName}` });
    expect(await rotated.getByLabel("Bridge token").inputValue()).not.toBe(token);
    await rotated.getByRole("button", { name: "I have saved it" }).click();

    // Test page: lands in the queue.
    await row.getByRole("button", { name: `Print a test page on ${printerName}` }).click();
    await expect(gm.getByText(`Test page sent to ${printerName}`).first()).toBeVisible();
  });

  test("INT-04: the print queue shows the job and a manager retries a failed one", async () => {
    await settingsTab(gm, "Print queue").click();
    await expect(gm.getByRole("heading", { name: "Print queue", level: 2, exact: true })).toBeVisible();
    const queue = gm.getByRole("table", { name: "Print queue" });
    const job = queue.getByRole("row").filter({ hasText: printerName }).first();
    await expect(job).toContainText("Waiting");
    await expectAccessible(gm);

    // Five failed attempts take minutes of back-off, so the journey marks the job failed directly.
    backendShell(`
from apps.printing.models import PrintJob, JobStatus
j = PrintJob.objects.filter(printer__name="${printerName}").order_by("-created_at").first()
j.status = JobStatus.DEAD
j.attempts = 5
j.last_error = "connection refused"
j.save()
print("OK=1")
`);
    await gm.getByRole("button", { name: "Refresh" }).click();
    await expect(job).toContainText("Failed");
    await expect(job).toContainText("connection refused");
    await expectAccessible(gm);
    await job.getByRole("button", { name: /^Retry/ }).click();
    await expect(gm.getByText(/is queued to print again/).first()).toBeVisible();
    await expect(job).toContainText("Waiting");
    await expect(job.getByRole("button", { name: /^Retry/ })).toHaveCount(0);
  });

  test("POS-07: the POS prints a receipt (queued offline, sent once back) and the KDS prints a chit", async ({
    browser,
  }) => {
    test.setTimeout(180_000);
    const api = await apiAs(browser, "gm");
    const L = `/api/v1/locations/${await downtownId(api)}`;
    // A kitchen printer for chits; the receipt printer was added above.
    await api.write("POST", `${L}/print/printers`, { name: `E2E Pass ${stamp}`, kind: "kitchen", width: 42 });

    // Register a POS tablet and a fry KDS.
    const { code: posCode } = (await api.write("POST", `${L}/devices/codes`, { kind: "pos" })) as { code: string };
    const { code: kdsCode } = (await api.write("POST", `${L}/devices/codes`, { kind: "kds" })) as { code: string };
    const posContext = await browser.newContext({ viewport: { width: 1180, height: 820 } });
    const pos = await posContext.newPage();
    await pos.goto("/pos");
    await pos.getByLabel("Registration code").fill(posCode);
    await pos.getByLabel("Device name").fill("E2E print POS");
    await pos.getByRole("button", { name: "Register tablet" }).click();
    const kdsContext = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const kds = await kdsContext.newPage();
    await kds.goto("/kds");
    await kds.getByLabel("Registration code").fill(kdsCode);
    await kds.getByLabel("Device name").fill("E2E print KDS");
    await kds.getByRole("button", { name: "Register tablet" }).click();
    await kds.getByRole("button", { name: /^Fry/ }).click();
    await expect(kds.getByRole("heading", { level: 1, name: "Fry" })).toBeVisible();

    // A shift manager opens the drawer if it is not open yet, then takes a cash counter order.
    await expect(pos.getByRole("heading", { name: "Enter your PIN" })).toBeVisible();
    await enterPin(pos, PIN_SHIFT);
    await expect(pos.getByRole("heading", { name: "Tables", level: 1 })).toBeVisible();
    await pos.getByRole("button", { name: "Cash drawer" }).click();
    const front = pos.getByRole("listitem").filter({ hasText: "Front drawer" });
    const float = front.getByLabel("Counted float");
    await expect(float.or(front.getByText(/^Opened by/))).toBeVisible();
    if (await float.isVisible()) {
      await float.fill("150.00");
      await front.getByRole("button", { name: "Open drawer" }).click();
    }
    const useHere = front.getByRole("button", { name: "Use this drawer on this tablet" });
    if (await useHere.isVisible()) await useHere.click();
    await pos.getByRole("button", { name: "Back" }).click();

    await pos.getByRole("button", { name: "Counter order" }).first().click();
    await pos.getByRole("navigation", { name: "Menu categories" }).getByRole("button", { name: "Mains" }).click();
    await pos
      .getByRole("region", { name: "Menu items" })
      .getByRole("button", { name: /^Fish & chips/ })
      .click();
    await pos
      .getByRole("complementary", { name: /^Check for/ })
      .getByRole("button", { name: "Pay" })
      .click();
    await pos.getByRole("radio", { name: "Cash" }).click();
    await pos.getByRole("button", { name: /^Take .* cash$/ }).click();
    await expect(pos.getByText("Paid in full")).toBeVisible();
    await pos.getByRole("button", { name: "Close check" }).click();
    const banner = pos.getByText(/^Order #\d+ is paid and sent to the kitchen\.$/);
    await expect(banner).toBeVisible();
    const orderNumber = Number((await banner.textContent())?.match(/#(\d+)/)?.[1]);

    const jobs = () => api.get<{ kind: string; title: string; status: string }[]>(`${L}/print/jobs`);
    const count = async (kind: string) => (await jobs()).filter((j) => j.kind === kind).length;
    const receipts0 = await count("receipt");
    const chits0 = await count("chit");

    // Receipt: queued once with an idempotency key, then confirmed.
    const printReceipt = pos.getByRole("button", { name: "Print receipt" });
    await expectAccessible(pos);
    await printReceipt.click();
    await expect(pos.getByText("Sent to the printer.", { exact: true })).toBeVisible();
    await expect.poll(() => count("receipt")).toBe(receipts0 + 1);

    // Offline: the tablet keeps the request and says so; back online it goes through, once.
    await posContext.setOffline(true);
    await printReceipt.click();
    await expect(pos.getByText(/No connection\. It will print when the tablet is back online\./)).toBeVisible();
    await expectAccessible(pos);
    expect(await count("receipt")).toBe(receipts0 + 1);
    await posContext.setOffline(false);
    await expect(pos.getByText("Sent to the printer.", { exact: true })).toBeVisible({ timeout: 40_000 });
    await expect.poll(() => count("receipt")).toBe(receipts0 + 2);

    // KDS: Print chit on the fry ticket.
    const ticket = kds.getByRole("article", { name: `Order #${orderNumber}` });
    await expect(ticket).toBeVisible({ timeout: 20_000 });
    await expectAccessible(kds);
    await ticket.getByRole("button", { name: "Print chit" }).click();
    await expect(ticket.getByText("Sent to the printer.", { exact: true })).toBeVisible();
    await expect.poll(() => count("chit")).toBe(chits0 + 1);

    await posContext.close();
    await kdsContext.close();
    await api.context.close();
  });
});
