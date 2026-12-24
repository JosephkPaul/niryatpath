import { defineConfig, devices } from "@playwright/test";

const url = process.env.NIRYAT_URL ?? "http://127.0.0.1:8000";

/**
 * The journeys run against the real API and the real rules engine. `NIRYAT_URL` names a running app, as `check.cmd` does,
 * for example one in containers. Without it the servers are started here, unless they run already.
 */
export default defineConfig({
  testDir: "e2e",
  timeout: 45_000,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: 2,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "line",
  use: {
    baseURL: url,
    trace: "retain-on-failure",
    // Windows always has Edge, so nothing has to be downloaded there.
    ...(process.platform === "win32" ? { channel: "msedge" } : {}),
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1280, height: 900 } } },
    { name: "phone", use: { ...devices["Pixel 7"] }, testMatch: /pages/ },
  ],
  webServer: process.env.NIRYAT_URL
    ? undefined
    : [
        {
          command: "java -jar ../services/rules-engine/target/rules-engine.jar",
          url: "http://127.0.0.1:8081/actuator/health/readiness",
          reuseExistingServer: true,
          timeout: 60_000,
        },
        {
          command: "uv run niryat serve",
          cwd: "..",
          url: `${url}/readyz`,
          reuseExistingServer: true,
          timeout: 90_000,
        },
      ],
});
