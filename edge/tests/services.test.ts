/** The operator's page about the free services: right numbers, no guesses, and one broken service does not hide the others. */

import { afterAll, beforeAll, beforeEach, expect, test, vi } from "vitest";
import type { FreeService, Meter } from "../../web/src/files/contract.ts";
import { storage_fails } from "../dev/local.ts";
import { resetUsage, usage } from "../dev/usage.ts";
import { Database } from "../src/db.ts";
import type { Env } from "../src/env.ts";
import { freeServices } from "../src/services.ts";
import { Storage } from "../src/storage.ts";
import { type App, type Guest, ok, PDF, passage, startApp, upload } from "./app.ts";

let app: App;
let owner: Guest;

beforeAll(async () => {
  app = await startApp();
}, 60_000);
afterAll(() => app.close());
beforeEach(async () => {
  await app.local.db.exec("DELETE FROM users; DELETE FROM counters;");
  resetUsage();
  vi.spyOn(console, "error").mockImplementation(() => {});
  owner = await app.join("Owner", true);
});

const find = (services: FreeService[], name: Meter["name"]) =>
  services.flatMap(({ meters }) => meters).find((meter) => meter.name === name);
const readings = (services: FreeService[]) =>
  Object.fromEntries(services.map(({ name, reading }) => [name, reading]));

/** The same code without the Worker around it, so that keys and time can change. */
function read(changes: Partial<Env> = {}, now = new Date()) {
  const env = {
    LOCAL_URL: app.local.url,
    DATABASE_URL: "postgresql://niryat_edge:local@local.test/niryat",
    STORAGE_BUCKET: "niryatpath",
    STORAGE_REGION: "ap-southeast-1",
    STORAGE_KEY_ID: "local",
    STORAGE_SECRET: "local",
    CLOUDFLARE_ACCOUNT_ID: "local",
    USAGE_KEY_CLOUDFLARE: "local-usage-key",
    NEON_PROJECT_ID: "local-project-1",
    USAGE_KEY_NEON: "local-usage-key",
    REPOSITORY_OWNER: "local",
    USAGE_KEY_GITHUB: "local-usage-key",
    ...changes,
  } as Env;
  return freeServices(env, new Database(env), new Storage(env), now);
}

test("the operator sees what each service has counted", async () => {
  await upload(owner, "Law.pdf", [passage(1, "The exporter keeps the records.")]);
  const services = await ok<FreeService[]>(owner.call("GET", "services"));
  expect(readings(services)).toEqual({
    cloudflare: "read",
    neon: "read",
    github: "read",
    render: "not_offered",
    gmail: "not_offered",
    databricks: "not_offered",
  });
  expect(find(services, "ai_units")).toMatchObject({ used: 2431.5, limit: 10_000, counted_by: "service" });
  expect(find(services, "requests")).toMatchObject({ used: 812, limit: 100_000 });
  expect(find(services, "compute")?.used).toBeCloseTo(84.8);
  expect(find(services, "traffic")?.used).toBe(1_240_000_000);
  // 12.30 dollars are 2,050 minutes on Linux. Copilot does not belong here, and work in the public repository is free.
  expect(find(services, "actions")?.used).toBeCloseTo(2050);
  expect(find(services, "actions")?.limit).toBeCloseTo(2000);
  // 74.4 gigabyte-hours in the 744 hours of a month with 31 days.
  expect(find(services, "artifacts")?.used).toBeGreaterThan(0.99e8);
  expect(find(services, "artifacts")?.used).toBeLessThan(1.12e8);
  expect(find(services, "pdfs")).toMatchObject({ used: PDF.length, since: null, resets: null });
  expect(find(services, "database")?.used).toBeGreaterThan(1e6);
  // Nobody can read these, so there is no number.
  for (const name of ["server_hours", "server_traffic", "builds"] as const)
    expect(find(services, name)).toMatchObject({ used: null, counted_by: null });
});

test("nobody else sees them, and no key ever leaves the Worker", async () => {
  const guest = await app.join("Guest");
  expect((await guest.call("GET", "services")).status).toBe(403);
  expect(usage.seen).toEqual([]);
  const text = await (await owner.call("GET", "services")).text();
  expect(text).not.toContain("local-usage-key");
});

test("without keys there are only the numbers that the app counts itself", async () => {
  await app.local.db.exec(`INSERT INTO counters (name, since, value) VALUES
    ('units:asking', date_trunc('day', now(), 'UTC'), 300), ('units:reading', date_trunc('day', now(), 'UTC'), 50),
    ('units:asking', date_trunc('day', now(), 'UTC') - interval '1 day', 7000),
    ('traffic', date_trunc('month', now(), 'UTC'), 9e6), ('traffic', date_trunc('month', now(), 'UTC') - interval '1 month', 4e9)`);
  const services = await read({ USAGE_KEY_CLOUDFLARE: "", USAGE_KEY_NEON: "", USAGE_KEY_GITHUB: "" });
  expect(readings(services)).toMatchObject({ cloudflare: "no_key", neon: "no_key", github: "no_key" });
  expect(usage.seen).toEqual([]);
  expect(find(services, "ai_units")).toMatchObject({ used: 350, counted_by: "app" });
  expect(find(services, "traffic")).toMatchObject({ used: 9e6, counted_by: "app" });
  expect(find(services, "database")?.counted_by).toBe("service");
  for (const name of ["requests", "compute", "actions", "artifacts"] as const)
    expect(find(services, name)?.used).toBeNull();
});

test("a service that fails shows no number, and the others stay", async () => {
  usage.answers["console.neon.tech"] = { status: 500, body: {} };
  // Cloudflare says no with the status 200.
  usage.answers["api.cloudflare.com"] = {
    status: 200,
    body: {
      data: null,
      errors: [{ message: "not authorized for that account", extensions: { code: "authz" } }],
    },
  };
  storage_fails.now = true;
  const services = await read({ USAGE_KEY_GITHUB: "too-old" }).finally(() => {
    storage_fails.now = false;
  });
  expect(readings(services)).toMatchObject({ cloudflare: "refused", neon: "silent", github: "refused" });
  expect(find(services, "ai_units")).toMatchObject({ used: 0, counted_by: "app" });
  for (const name of ["requests", "compute", "actions", "pdfs"] as const)
    expect(find(services, name)).toMatchObject({ used: null, counted_by: null });
  expect(find(services, "database")?.used).toBeGreaterThan(1e6);
});

test("a key that does not even look like one is refused too", async () => {
  usage.answers["api.cloudflare.com"] = { status: 400, body: { success: false } };
  expect(readings(await read())).toMatchObject({ cloudflare: "refused", neon: "read" });
});

test("without the list of public repositories there is no number of minutes", async () => {
  usage.answers["api.github.com/users/local/repos"] = { status: 500, body: {} };
  const services = await read();
  expect(readings(services)).toMatchObject({ github: "silent", cloudflare: "read" });
  expect(find(services, "actions")).toMatchObject({ used: null, counted_by: null });
});

test("a changed answer is an error and never a zero", async () => {
  usage.answers["console.neon.tech"] = { status: 200, body: { project: { name: "niryatpath" } } };
  usage.answers["api.github.com"] = { status: 200, body: { message: "moved" } };
  usage.answers["api.cloudflare.com"] = {
    status: 200,
    body: { data: { viewer: { accounts: [{ models: [{ sum: {} }], requests: [] }] } } },
  };
  const services = await read();
  expect(readings(services)).toMatchObject({ cloudflare: "silent", neon: "silent", github: "silent" });
});

test("a day and a month end at midnight in Greenwich, also at the end of the year", async () => {
  usage.answers["api.cloudflare.com"] = {
    status: 200,
    body: { data: { viewer: { accounts: [{ models: [], requests: [] }] } } },
  };
  const services = await read({}, new Date("2026-12-31T23:30:00Z"));
  // No row means that nothing was used.
  expect(find(services, "requests")).toMatchObject({ used: 0, resets: "2027-01-01T00:00:00.000Z" });
  expect(find(services, "actions")).toMatchObject({
    since: "2026-12-01T00:00:00.000Z",
    resets: "2027-01-01T00:00:00.000Z",
  });
  expect(usage.seen).toContain("api.github.com/users/local/settings/billing/usage?year=2026&month=12");
});

test("every email of the app is counted", async () => {
  const friend = await ok<{ id: string }>(
    owner.call("POST", "people", { email: "friend@example.com", name: "Friend" }),
  );
  await ok(owner.call("POST", `people/${friend.id}/invitation`));
  await ok(app.call("POST", "sign-in/code", { email: "friend@example.com" }));
  await expect
    .poll(async () => find(await ok<FreeService[]>(owner.call("GET", "services")), "emails"))
    .toMatchObject({ used: 2, limit: 500, counted_by: "app" });
});
