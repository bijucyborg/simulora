import { defineConfig } from "@playwright/test";

// Runs against a running stack (see CLAUDE.md in this folder). Needs no AI model.
export default defineConfig({
  testDir: "e2e",
  globalSetup: "./e2e/setup.ts",
  timeout: 1_800_000,
  workers: 2,
  use: { baseURL: process.env.BASE_URL ?? "http://localhost:8080", channel: "chrome", storageState: "test-results/admin.json", viewport: { width: 1440, height: 900 } },
});
