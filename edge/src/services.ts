/**
 * What the free plans allow, and how much of it is used. For the operator only.
 *
 * A number is shown only if somebody has counted it: the service itself, or this app. Everything else stays empty, because a guess
 * that looks like a number is worse than none. The keys can only read, and without one its service is simply not connected yet.
 */

import type { FreeService, Meter, Reading } from "../../web/src/files/contract.ts";
import { counters } from "./budget.ts";
import { type Database, sql } from "./db.ts";
import type { Env } from "./env.ts";
import type { Storage } from "./storage.ts";

const GB = 1e9;
/** The free plans as their documentation describes them on 29 December 2026, see docs/live.md. */
export const FREE = {
  ai_units: 10_000,
  requests: 100_000,
  emails: 500,
  compute_hours: 100,
  database: GB,
  pdfs: 5 * GB,
  neon_traffic: 5 * GB,
  render_hours: 750,
  render_traffic: 5 * GB,
  render_builds: 500,
  /** GitHub gives 12 dollars of computing time a month, and a minute on Linux costs 0.006 dollars of it. */
  github_dollars: 12,
  github_artifacts: 0.5 * GB,
} as const;
export const LINUX_MINUTE = 0.006;
const HOUR = 3_600_000;
const PATIENCE = 8000;

interface Period {
  since: string;
  resets: string;
}

function today(now: Date): Period {
  const start = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  return { since: new Date(start).toISOString(), resets: new Date(start + 24 * HOUR).toISOString() };
}

function thisMonth(now: Date): Period {
  const [year, month] = [now.getUTCFullYear(), now.getUTCMonth()];
  return {
    since: new Date(Date.UTC(year, month)).toISOString(),
    resets: new Date(Date.UTC(year, month + 1)).toISOString(),
  };
}

/** Storage never starts again. It gets free only when something is deleted. */
const always = { since: null, resets: null };

/** The service refuses the key: it is wrong, has run out, or may not read this. */
class Refused extends Error {}

async function readFrom(env: Env, url: string, key: string, body?: object): Promise<unknown> {
  const { host, pathname, search } = new URL(url);
  const answer = await fetch(env.LOCAL_URL ? `${env.LOCAL_URL}/usage/${host}${pathname}${search}` : url, {
    method: body ? "POST" : "GET",
    headers: {
      authorization: `Bearer ${key}`,
      accept: "application/json",
      "content-type": "application/json",
      "user-agent": "usage-page", // GitHub answers nobody without a name
    },
    body: body ? JSON.stringify(body) : null,
    redirect: "manual", // the key must not travel to another address
    signal: AbortSignal.timeout(PATIENCE),
  });
  // Cloudflare says 400 to a key that does not look like one.
  if ([400, 401, 403, 404].includes(answer.status)) {
    await answer.body?.cancel();
    throw new Refused(`status ${answer.status}`);
  }
  if (!answer.ok) throw new Error(`status ${answer.status}`);
  return answer.json();
}

/** A number of the service. A missing one is an error and never a zero. */
function numberOf(value: unknown, name: string): number {
  if (typeof value !== "number" || !Number.isFinite(value)) throw new Error(`no number for ${name}`);
  return value;
}

const CLOUDFLARE_QUERY = `query ($account: String!, $since: Time!, $until: Time!) {
  viewer { accounts(filter: { accountTag: $account }) {
    models: aiInferenceAdaptiveGroups(limit: 1000, filter: { datetime_geq: $since, datetime_lt: $until }) { sum { totalNeurons } }
    requests: workersInvocationsAdaptive(limit: 1000, filter: { datetime_geq: $since, datetime_lt: $until }) { sum { requests } }
  } }
}`;

interface CloudflareAnswer {
  errors?: { message: string; extensions?: { code?: string } }[] | null;
  data?: {
    viewer?: {
      accounts?: { models: { sum: { totalNeurons: number } }[]; requests: { sum: { requests: number } }[] }[];
    };
  } | null;
}

export async function readCloudflare(env: Env, account: string, key: string, now: Date) {
  const { since, resets } = today(now);
  const answer = (await readFrom(env, "https://api.cloudflare.com/client/v4/graphql", key, {
    query: CLOUDFLARE_QUERY,
    variables: { account, since, until: resets },
  })) as CloudflareAnswer;
  const [problem] = answer.errors ?? [];
  // It says no with the status 200.
  if (problem) {
    const isRefused = /authz|not authorized|does not have access/i.test(
      `${problem.extensions?.code} ${problem.message}`,
    );
    throw new (isRefused ? Refused : Error)(problem.message.slice(0, 120));
  }
  const found = answer.data?.viewer?.accounts?.[0];
  if (!found) throw new Refused("the key does not know this account");
  // Without a row nothing was used today.
  return {
    ai_units: found.models.reduce((all, { sum }) => all + numberOf(sum.totalNeurons, "units"), 0),
    requests: found.requests.reduce((all, { sum }) => all + numberOf(sum.requests, "requests"), 0),
  };
}

export async function readNeon(env: Env, project: string, key: string) {
  const url = `https://console.neon.tech/api/v2/projects/${encodeURIComponent(project)}`;
  const answer = (await readFrom(env, url, key)) as { project?: Record<string, unknown> };
  const found = answer.project ?? {};
  return {
    compute_hours: numberOf(found.compute_time_seconds, "computing time") / 3600,
    traffic: numberOf(found.data_transfer_bytes, "traffic"),
    since: new Date(String(found.consumption_period_start)).toISOString(),
    resets: new Date(String(found.consumption_period_end)).toISOString(),
  };
}

interface GitHubItem {
  product: string;
  unitType: string;
  quantity: number;
  grossAmount: number;
  repositoryName?: string;
}

export async function readGitHub(env: Env, user: string, key: string, now: Date) {
  const month = `year=${now.getUTCFullYear()}&month=${now.getUTCMonth() + 1}`;
  const account = `https://api.github.com/users/${encodeURIComponent(user)}`;
  const [{ usageItems }, open] = (await Promise.all([
    readFrom(env, `${account}/settings/billing/usage?${month}`, key),
    readFrom(env, `${account}/repos?sort=pushed&per_page=100`, key), // this list has only the public ones
  ])) as [{ usageItems?: GitHubItem[] }, { name: string }[]];
  if (!usageItems) throw new Error("no list of usage");
  if (!Array.isArray(open)) throw new Error("no list of repositories");
  // GitHub lists the work of public repositories with its price too, but it is free and takes nothing from the limit.
  const isFree = new Set(open.map(({ name }) => name.toLowerCase()));
  const actions = usageItems.filter(
    ({ product, repositoryName = "" }) =>
      product.toLowerCase() === "actions" && !isFree.has(repositoryName.toLowerCase().replace(/^.*\//, "")),
  );
  const isStorage = ({ unitType }: GitHubItem) => /hours$/i.test(unitType);
  const dollars = actions
    .filter((item) => !isStorage(item))
    .reduce((all, item) => all + numberOf(item.grossAmount, "minutes"), 0);
  const gigabyteHours = actions
    .filter(isStorage)
    .reduce((all, item) => all + numberOf(item.quantity, "storage"), 0);
  const { since, resets } = thisMonth(now);
  // The free half gigabyte counts for every hour of the month. So this is the part of the whole month that is used up.
  const hours = (Date.parse(resets) - Date.parse(since)) / HOUR;
  return { minutes: dollars / LINUX_MINUTE, artifacts: (gigabyteHours * GB) / hours };
}

/** What this app has counted itself, and the space that is really in use. */
async function readOwn(db: Database) {
  const kept = [counters.asking(), counters.reading(), counters.mails(), counters.traffic()];
  const [counted = [], [database] = []] = await db.all(
    null,
    ...[
      sql`SELECT name, since, value FROM counters WHERE name = ANY(${kept.map(({ name }) => name)}::text[])
        AND since >= ${counters.traffic().since}::timestamptz`,
      // Neon's limit is for all databases together, for example during the way back from a backup.
      sql`SELECT sum(pg_database_size(oid))::bigint AS bytes FROM pg_database WHERE has_database_privilege(oid, 'CONNECT')`,
    ],
  );
  const [asking = 0, reading = 0, emails = 0, traffic = 0] = kept.map(({ name, since }) =>
    Number(
      counted.find((row) => row.name === name && Date.parse(String(row.since)) === Date.parse(since))
        ?.value ?? 0,
    ),
  );
  return { ai_units: asking + reading, emails, traffic, database: Number(database?.bytes) };
}

/** Reads one service. What goes wrong there must not hide the numbers of the others. */
async function attempt<T>(
  name: string,
  work: (() => Promise<T>) | null,
): Promise<{ reading: Reading; found: T | null }> {
  if (!work) return { reading: "no_key", found: null };
  try {
    return { reading: "read", found: await work() };
  } catch (error) {
    console.error("usage_not_read", name, String(error).slice(0, 200));
    return { reading: error instanceof Refused ? "refused" : "silent", found: null };
  }
}

export async function freeServices(
  env: Env,
  db: Database,
  storage: Storage,
  now = new Date(),
): Promise<FreeService[]> {
  const { CLOUDFLARE_ACCOUNT_ID: account, USAGE_KEY_CLOUDFLARE: cloudflareKey } = env;
  const { NEON_PROJECT_ID: project, USAGE_KEY_NEON: neonKey } = env;
  const { REPOSITORY_OWNER: user, USAGE_KEY_GITHUB: githubKey } = env;
  const [own, pdfs, cloudflare, neon, github] = await Promise.all([
    readOwn(db),
    attempt("storage", async () =>
      (await storage.list()).reduce((all, { bytes }) => all + numberOf(bytes, "a stored PDF"), 0),
    ),
    attempt(
      "cloudflare",
      account && cloudflareKey ? () => readCloudflare(env, account, cloudflareKey, now) : null,
    ),
    attempt("neon", project && neonKey ? () => readNeon(env, project, neonKey) : null),
    attempt("github", user && githubKey ? () => readGitHub(env, user, githubKey, now) : null),
  ]);
  const [day, month] = [today(now), thisMonth(now)];
  const period = neon.found ? { since: neon.found.since, resets: neon.found.resets } : month;
  const meter = (
    name: Meter["name"],
    used: number | null | undefined,
    limit: number,
    when: Period | typeof always,
  ): Meter => ({
    name,
    used: used ?? null,
    limit,
    counted_by: used === null || used === undefined ? null : "service",
    ...when,
  });
  const byApp = (counted: Meter): Meter => ({ ...counted, counted_by: "app" });

  return [
    {
      name: "cloudflare",
      reading: cloudflare.reading,
      meters: [
        cloudflare.found
          ? meter("ai_units", cloudflare.found.ai_units, FREE.ai_units, day)
          : byApp(meter("ai_units", own.ai_units, FREE.ai_units, day)),
        meter("requests", cloudflare.found?.requests, FREE.requests, day),
      ],
    },
    {
      name: "neon",
      reading: neon.reading,
      meters: [
        meter("compute", neon.found?.compute_hours, FREE.compute_hours, period),
        meter("database", own.database, FREE.database, always),
        meter("pdfs", pdfs.found, FREE.pdfs, always),
        // Neon's number is for the database. The opened PDFs come from its storage, and the app counts them.
        neon.found
          ? meter("traffic", neon.found.traffic + own.traffic, FREE.neon_traffic, period)
          : byApp(meter("traffic", own.traffic, FREE.neon_traffic, month)),
      ],
    },
    {
      name: "github",
      reading: github.reading,
      meters: [
        meter("actions", github.found?.minutes, FREE.github_dollars / LINUX_MINUTE, month),
        meter("artifacts", github.found?.artifacts, FREE.github_artifacts, month),
      ],
    },
    {
      name: "render",
      reading: "not_offered",
      meters: [
        meter("server_hours", null, FREE.render_hours, month),
        meter("server_traffic", null, FREE.render_traffic, month),
        meter("builds", null, FREE.render_builds, month),
      ],
    },
    { name: "gmail", reading: "not_offered", meters: [byApp(meter("emails", own.emails, FREE.emails, day))] },
    { name: "databricks", reading: "not_offered", meters: [] },
  ];
}
