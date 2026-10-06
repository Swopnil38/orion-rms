import { expect, test, type Browser, type Page } from "@playwright/test";

import { expectAccessible, signIn } from "./helpers";

/**
 * People and numbers (R1): the schedule journey (J-08), the time clock journey (J-09), and the
 * manager's reports (FIN-01/02/03, J-04 close) and audit log (PLT-05).
 */

async function locationBase(page: Page): Promise<string> {
  await expect(page).toHaveURL(/\/m\/[0-9a-f-]+/);
  const match = /\/m\/([0-9a-f-]+)/.exec(page.url());
  return `/m/${match![1]}`;
}

async function staffPage(browser: Browser, who: string): Promise<Page> {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    permissions: ["geolocation"],
    geolocation: { latitude: 40.7128, longitude: -74.006 },
  });
  const page = await context.newPage();
  await signIn(page, who);
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  return page;
}

test("J-08: a manager builds and publishes next week and the server sees it in the staff app", async ({
  page,
  browser,
}) => {
  const note = `J-08 ${Date.now()}`;
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Schedule" }).click();
  await expect(page.getByRole("heading", { name: "Schedule", level: 1 })).toBeVisible();
  await expect(page.getByRole("table", { name: /Schedule for the week of/ })).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("button", { name: "Next week" }).click();
  await expect(page).toHaveURL(/week=/);

  // Add Sofia's Tuesday shift from the grid.
  await page.getByRole("button", { name: /^Add a shift for Sofia Server on Tuesday/ }).click();
  const sheet = page.getByRole("dialog", { name: "Add shift" });
  await expect(sheet).toBeVisible();
  await sheet.getByLabel("Start").fill("16:00");
  await sheet.getByLabel("End").fill("22:00");
  await sheet.getByLabel("Notes").fill(note);
  await expectAccessible(page);
  await sheet.getByRole("button", { name: "Add shift" }).click();
  await expect(page.getByText("Shift added", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("button", { name: /^Sofia Server, Tuesday.*Draft/ }).filter({ hasText: note }),
  ).toBeVisible();

  // Forecast drives labor %.
  await page.getByRole("button", { name: "Set forecast" }).click();
  const forecast = page.getByRole("dialog", { name: /Sales forecast for the week of/ });
  await forecast.getByLabel(/Forecast net sales/).fill("1000");
  await forecast.getByRole("button", { name: "Save forecast" }).click();
  await expect(page.getByText("Forecast saved", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Week summary" }).getByText(/^\d+(\.\d)?%$/)).toBeVisible();

  // Publish.
  await page.getByRole("button", { name: "Publish week" }).click();
  const confirm = page.getByRole("dialog", { name: /Publish the week of/ });
  await expect(confirm).toContainText("1 person is notified");
  await confirm.getByRole("button", { name: "Publish week" }).click();
  await expect(page.getByText("Week published. The team has been notified.", { exact: true })).toBeVisible();
  await expect(page.getByText(/^Published /)).toBeVisible();

  // The server opens the staff app from the Today page and sees the shift.
  const staff = await staffPage(browser, "server");
  await staff.getByRole("link", { name: "My shifts and time clock" }).click();
  await expect(staff.getByRole("heading", { name: "Hi Sofia" })).toBeVisible();
  const myShifts = staff.getByRole("list").filter({ hasText: note });
  await expect(myShifts.getByText(note, { exact: false })).toBeVisible();
  await expect(myShifts.getByText("4:00 PM – 10:00 PM").first()).toBeVisible();
  await expectAccessible(staff);
  await staff.context().close();
});

test("J-09: a server clocks in, takes a break and clocks out; the manager fixes the entry with a reason", async ({
  page,
  browser,
}) => {
  const staff = await staffPage(browser, "server");
  await staff.getByRole("link", { name: "My shifts and time clock" }).click();
  await staff.getByRole("navigation", { name: "Staff app" }).getByRole("link", { name: "Time clock" }).click();
  await expect(staff.getByRole("heading", { name: "Time clock" })).toBeVisible();
  await expect(staff.getByText("Off the clock")).toBeVisible();
  await expectAccessible(staff);

  await staff.getByRole("button", { name: "Clock in" }).click();
  // Early or unscheduled clock-in needs a manager's PIN on this phone (J-09).
  const approval = staff.getByRole("dialog", { name: "Manager approval" });
  const onClock = staff.getByText("Clocked in at", { exact: false });
  await expect(approval.or(onClock)).toBeVisible();
  if (await approval.isVisible()) {
    await expectAccessible(staff);
    for (const digit of "2000") await approval.getByRole("button", { name: `Digit ${digit}` }).click();
  }
  await expect(onClock).toBeVisible();
  await expect(staff.getByText("You're clocked in", { exact: true })).toBeVisible();

  await staff.getByRole("button", { name: "Start break" }).click();
  await expect(staff.getByText("On break since", { exact: false })).toBeVisible();
  await staff.getByRole("button", { name: "End break" }).click();
  await expect(staff.getByText("Clocked in at", { exact: false })).toBeVisible();
  await expect(staff.getByText("Breaks this shift")).toBeVisible();
  await staff.getByRole("button", { name: "Clock out" }).click();
  await expect(staff.getByText("Off the clock")).toBeVisible();
  await staff.context().close();

  // The manager edits the entry; a reason is required and the edit is audited.
  await signIn(page, "gm");
  const base = await locationBase(page);
  await page.goto(`${base}/timesheets`);
  await expect(page.getByRole("heading", { name: "Timesheets" })).toBeVisible();
  const row = page.getByRole("row").filter({ hasText: "Sofia Server" }).first();
  await expect(row).toBeVisible();
  await expectAccessible(page);
  await row.getByRole("button", { name: "Edit Sofia Server's time entry" }).click();
  const sheet = page.getByRole("dialog", { name: "Edit Sofia Server's entry" });
  // Move the clock-in one minute earlier than it is now, so the edit stays on the same business day
  // whatever time of day the suite runs.
  const clockIn = sheet.getByRole("group", { name: "Clock in" }).getByLabel("Time");
  const [hh = 0, mm = 0] = (await clockIn.inputValue()).split(":").map(Number);
  const earlier = Math.max(0, hh * 60 + mm - 1);
  await clockIn.fill(`${String(Math.floor(earlier / 60)).padStart(2, "0")}:${String(earlier % 60).padStart(2, "0")}`);
  await sheet.getByRole("button", { name: "Save change" }).click();
  await expect(sheet.getByText("Give a reason for the change.")).toBeVisible();
  await sheet.getByLabel("Reason for the change").fill("Forgot to clock in on time");
  await sheet.getByRole("button", { name: "Save change" }).click();
  await expect(page.getByText("Time entry updated", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("row").filter({ hasText: "Sofia Server" }).filter({ hasText: "Edited" }).first(),
  ).toBeVisible();

  // Weekly timesheet shows Sofia with regular / overtime split.
  await page.getByRole("tab", { name: "Week" }).click();
  await expect(page.getByRole("table", { name: /Timesheet for the week of/ })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "Sofia Server" })).toBeVisible();
  await expectAccessible(page);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download payroll CSV" }).click();
  expect((await download).suggestedFilename()).toMatch(/^payroll-\d{4}-\d{2}-\d{2}-generic\.csv$/);

  // The edit is in the audit log with its before/after values.
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Audit log" }).click();
  await page.getByLabel("Action").fill("staff.time_edited");
  await page.getByRole("button", { name: "Apply filters" }).click();
  const entry = page.getByRole("row").filter({ hasText: "Forgot to clock in on time" }).first();
  await expect(entry).toBeVisible();
  await entry.getByRole("button", { name: "Show before and after for staff.time_edited" }).click();
  await expect(page.getByRole("table", { name: "Before and after values for staff.time_edited" })).toBeVisible();
  await expectAccessible(page);
});

test("reports: live dashboard, end-of-day report with CSV and PDF, shift reports and team settings", async ({
  page,
}) => {
  await signIn(page, "gm");
  await expect(page.getByRole("heading", { name: "Today", exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Today at a glance" }).getByText("Net sales")).toBeVisible();
  await expect(page.getByRole("heading", { name: "86 list" })).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Reports" }).click();
  await expect(page.getByRole("heading", { name: "Reports" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Summary" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Payments by type" })).toBeVisible();
  await expectAccessible(page);

  const csv = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download Sales by category as CSV" }).click();
  expect((await csv).suggestedFilename()).toMatch(/^eod-\d{4}-\d{2}-\d{2}-category\.csv$/);
  const pdf = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download PDF" }).click();
  expect((await pdf).suggestedFilename()).toMatch(/^eod-\d{4}-\d{2}-\d{2}\.pdf$/);

  await page.getByRole("tab", { name: "Tip pool" }).click();
  await expect(page.getByText("Tips in the pool:")).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("tab", { name: "Shift reports" }).click();
  await page.getByLabel("Person").selectOption({ label: "Sofia Server" });
  await expect(page.getByRole("heading", { name: "Sofia Server" })).toBeVisible();
  await expect(page.getByText(/Cash owed to the house|House owes you/)).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Team" }).click();
  await expect(page.getByRole("heading", { name: "Team" })).toBeVisible();
  await page.getByRole("button", { name: "Sofia Server" }).click();
  await expect(
    page.getByRole("dialog", { name: "Sofia Server" }).getByRole("heading", { name: "Wage rates" }),
  ).toBeVisible();
  await expectAccessible(page);
  await page.getByRole("dialog", { name: "Sofia Server" }).getByRole("button", { name: "Close" }).click();
  await page.getByRole("tab", { name: "Labor settings" }).click();
  await expect(page.getByText("Configurable defaults, not legal advice")).toBeVisible();
  await expectAccessible(page);
});
