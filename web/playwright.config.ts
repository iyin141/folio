import { defineConfig, devices } from "@playwright/test";

// Builds with the mock API switched on, serves the standalone-equivalent `next start` on 3010, runs the specs.
export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:3010", trace: "retain-on-failure" },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"], channel: process.env.PW_CHANNEL ?? undefined, viewport: { width: 1280, height: 900 } } }],
  webServer: {
    command: "pnpm build && pnpm start",
    url: "http://localhost:3010/mock/health",
    reuseExistingServer: true,
    timeout: 240_000,
    env: { NEXT_PUBLIC_MOCK: "1" },
  },
});
