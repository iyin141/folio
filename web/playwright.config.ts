import { defineConfig, devices } from "@playwright/test";

// Builds with the mock API switched on, serves `next start` on PW_PORT (default 3010), runs the specs.
const PORT = process.env.PW_PORT ?? "3010";   // 3010 can be taken (another local stack publishes it)
export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: `http://localhost:${PORT}`, trace: "retain-on-failure" },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"], channel: process.env.PW_CHANNEL ?? undefined, viewport: { width: 1280, height: 900 } } }],
  webServer: {
    command: `pnpm build && pnpm exec next start -p ${PORT}`,
    url: `http://localhost:${PORT}/mock/health`,
    reuseExistingServer: true,
    timeout: 900_000,   // the build alone can take over 5 minutes on a loaded machine
    env: { NEXT_PUBLIC_MOCK: "1" },
  },
});
