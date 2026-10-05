import { defineConfig, devices } from "@playwright/test";

/**
 * Journeys run against a running stack (`make up && make seed`, or the CI services).
 * BASE_URL defaults to the Next.js app on :3000, which proxies /api to Django.
 */
export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  fullyParallel: false,
  retries: 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    // Lets a machine with a preinstalled Chromium skip `playwright install`.
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
      ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
      : {},
  },
  // 1000px tall so the whole sidebar is on screen: the nav scrolls when it is taller than the
  // window, and axe cannot read the contrast of items clipped by that scroll area.
  projects: [{ name: "desk", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 1000 } } }],
});
