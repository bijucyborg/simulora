import { defineConfig } from "@playwright/test";

// Runs against a running stack (docker compose up). Needs no AI model.
export default defineConfig({
  testDir: "e2e",
  timeout: 150_000,
  workers: 2,
  use: { baseURL: process.env.BASE_URL ?? "http://localhost:8080", channel: "chrome", viewport: { width: 1440, height: 900 } },
});
