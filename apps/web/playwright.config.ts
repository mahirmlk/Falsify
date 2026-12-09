import { defineConfig } from "@playwright/test";

/**
 * End-to-end journeys run against a REAL Falsify stack (Compose services:
 * web + API + worker + PostgreSQL). They are not run against mocks.
 *
 * Bring the stack up first:
 *   docker compose -f infra/compose/docker-compose.yml up --build
 * then:
 *   pnpm test:e2e
 *
 * Overrides: PLAYWRIGHT_BASE_URL (default http://127.0.0.1:3000),
 * FALSIFY_API_URL (default http://127.0.0.1:8000).
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 420_000,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://127.0.0.1:3000",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { browserName: "chromium" },
    },
  ],
});
