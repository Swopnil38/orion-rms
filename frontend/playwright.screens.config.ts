import { defineConfig } from "@playwright/test";

import base from "./playwright.config";

/** README screenshots: `make screens`. Same stack and sign-in as the journeys, different test folder. */
export default defineConfig({
  ...base,
  testDir: "./screens",
  testMatch: "capture.ts",
  reporter: "list",
  projects: [{ ...base.projects![0]!, use: { ...base.projects![0]!.use, deviceScaleFactor: 1 } }],
});
