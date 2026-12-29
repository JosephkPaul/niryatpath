/** Counts what the free limits allow, and stops a little earlier than the providers would. */

import type { Allowance } from "../../web/src/files/contract.ts";
import { LIMITS } from "../../web/src/files/contract.ts";
import { type Database, type Statement, sql } from "./db.ts";

/**
 * Cloudflare gives 10,000 units a day, and refuses everything after that. Reading new files has its own part, so that
 * one large upload in the morning cannot take away everybody's answers.
 */
export const ASKING_UNITS = 8900;
export const READING_UNITS = 1000;
/** Of one person, so that everybody gets a share. */
export const QUESTIONS = 20;
/** Neon stops the whole database at 5 GB a month. The rest is for the traffic of the database itself. */
export const TRAFFIC = 4e9;
/** The browser loads only the parts of a PDF that it shows (web/src/files/read.ts), and that is seldom more than this. */
export const OPENED = 3e6;
/** Neon refuses to write at 1 GB. */
export const DATABASE_BYTES = 900e6;
/** What a passage needs there: its text, its meaning and both indexes. Measured with real trade PDFs. */
export const PASSAGE_BYTES = 5000;
/** Of one person: about 4,000 pages. More than that for everybody would not fit into the database. */
export const PASSAGES = 13_000;
/** Each may store 400 MB, and there are 5 GB. */
export const PEOPLE = 12;

/** A counter that starts again by itself, because the time belongs to its name. */
export interface Counter {
  name: string;
  since: string;
  limit: number;
}

const day = () => `${new Date().toISOString().slice(0, 10)}T00:00:00Z`;
const month = () => `${new Date().toISOString().slice(0, 7)}-01T00:00:00Z`;

export const counters = {
  asking: (): Counter => ({ name: "units:asking", since: day(), limit: ASKING_UNITS }),
  reading: (): Counter => ({ name: "units:reading", since: day(), limit: READING_UNITS }),
  questions: (person: string): Counter => ({ name: `questions:${person}`, since: day(), limit: QUESTIONS }),
  /** Codes by email. Gmail sends 500 a day, and a stranger who knows an address must not use them up. */
  codes: (who: string): Counter => ({ name: `attempts:day:${who}`, since: day(), limit: 20 }),
  /** All emails of the app. Nothing stops at this limit, Gmail does. The operator sees the number. */
  mails: (): Counter => ({ name: "mails", since: day(), limit: 1e6 }),
  traffic: (): Counter => ({ name: "traffic", since: month(), limit: TRAFFIC }),
  /** Attempts to sign in within a quarter of an hour. `who` is a fingerprint and never an address. */
  attempts(who: string, limit: number): Counter {
    const quarter = Math.floor(Date.now() / 900_000) * 900_000;
    return { name: `attempts:${who}`, since: new Date(quarter).toISOString(), limit };
  },
};

/** Returns one row if there was enough left, and none if not. Two requests at once cannot both take the last part. */
export function take({ name, since, limit }: Counter, amount: number): Statement {
  return sql`INSERT INTO counters AS known (name, since, value)
    SELECT ${name}, ${since}::timestamptz, ${amount}::numeric WHERE ${amount}::numeric <= ${limit}::numeric
    ON CONFLICT (name, since) DO UPDATE SET value = known.value + excluded.value
    WHERE known.value + excluded.value <= ${limit}::numeric RETURNING value`;
}

/** Corrects an estimate after the fact. */
export function correct({ name, since }: Counter, amount: number): Statement {
  return sql`UPDATE counters SET value = greatest(value + ${amount}::numeric, 0)
    WHERE name = ${name} AND since = ${since}::timestamptz`;
}

export async function isTaken(db: Database, counter: Counter, amount: number): Promise<boolean> {
  return (await db.rows(null, take(counter, amount))).length > 0;
}

export async function allowance(db: Database, person: string, bytesUsed: number): Promise<Allowance> {
  const asked = counters.questions(person);
  const traffic = counters.traffic();
  const rows = await db.rows<{ name: string; value: number }>(
    null,
    sql`SELECT name, value FROM counters WHERE (name = ${asked.name} AND since = ${asked.since}::timestamptz)
      OR (name = ${traffic.name} AND since = ${traffic.since}::timestamptz)`,
  );
  const usedOf = (name: string) => rows.find((row) => row.name === name)?.value ?? 0;
  return {
    questions_left: Math.max(0, asked.limit - usedOf(asked.name)),
    questions: asked.limit,
    bytes_used: bytesUsed,
    bytes: LIMITS.bytesOfAll,
    can_open: usedOf(traffic.name) + OPENED <= traffic.limit,
  };
}
