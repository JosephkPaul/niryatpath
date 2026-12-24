import { defineConfig, devices } from "@playwright/test";

/** The live version on this computer: "npm run build:live", then "npx playwright test -c playwright.live.config.ts". */
export default defineConfig({
  testDir: "e2e-live",
  timeout: 90_000,
  forbidOnly: Boolean(process.env.CI),
  workers: 1, // all journeys share one small installation
  reporter: process.env.CI ? "github" : "line",
  use: {
    baseURL: "http://127.0.0.1:8787",
    ...(process.platform === "win32" ? { channel: "msedge" } : {}),
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1280, height: 860 } } },
    { name: "phone", use: { ...devices["Pixel 7"] }, testMatch: /looks/ },
  ],
  webServer: {
    command: "node dev/start.ts",
    cwd: "../edge",
    env: { TEMPORARY: "1" }, // together with DATABASE_URL, API_URL and ENGINE_URL, if they are set
    reuseExistingServer: !process.env.CI,
    url: "http://127.0.0.1:8787/api/v1/none",
    ignoreHTTPSErrors: true,
    timeout: 60_000,
  },
});
