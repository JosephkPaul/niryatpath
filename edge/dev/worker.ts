/** Runs the Worker in Cloudflare's own open-source runtime (workerd), connected to the stand-ins of local.ts. */

import { type ChildProcess, spawn } from "node:child_process";
import { join } from "node:path";
import { createTestHarness, type TestHarness } from "wrangler";

const FOLDER = join(import.meta.dirname, "..");

/** The same as in the environment "local" of wrangler.jsonc. They protect nothing. */
export const LOCAL_SECRETS = {
  JWT_SECRET: "local-secret-that-protects-nothing-0123456789",
  EDGE_KEY: "local-edge-key",
};

/** `API_URL` and `ENGINE_URL` are the programs on Render. By default nobody is there, as if they were asleep. */
export interface LocalVars {
  LOCAL_URL: string;
  PATIENCE?: string;
  API_URL?: string;
  ENGINE_URL?: string;
}

/** For tests: on any free port. */
export async function startWorker(vars: LocalVars): Promise<TestHarness> {
  const worker = createTestHarness({
    root: FOLDER,
    workers: [{ configPath: "wrangler.jsonc", env: "local", vars: { ...vars }, secrets: LOCAL_SECRETS }],
  });
  await worker.listen();
  return worker;
}

/** For people: on a known port, and it notices changes of the source. */
export function runWrangler(
  port: number,
  inspectorPort: number,
  vars: LocalVars,
  quiet = false,
): ChildProcess {
  const options = Object.entries(vars).flatMap(([name, value]) => ["--var", `${name}:${value}`]);
  const wrangler = join(FOLDER, "node_modules/wrangler/bin/wrangler.js");
  const places = ["--port", String(port), "--inspector-port", String(inspectorPort), "--ip", "127.0.0.1"];
  return spawn(process.execPath, [wrangler, "dev", "--env", "local", ...places, ...options], {
    cwd: FOLDER,
    stdio: quiet ? "ignore" : "inherit",
    env: { ...process.env, CI: "1", WRANGLER_SEND_METRICS: "false" },
  });
}
