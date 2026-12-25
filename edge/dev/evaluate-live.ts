/**
 * How good is the search with the models of the live version? evaluate.ts needs the documents and open models on a laptop. This
 * one asks the database and the models that people use. It only reads. "live-evaluate.yml" runs it, because the keys are there.
 *
 * evals/live-search.json has the questions, and for each one the hashes of the official passages that answer it.
 */

import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { wordsFor } from "../src/ask.ts";
import { Database } from "../src/db.ts";
import type { Env } from "../src/env.ts";
import { Models } from "../src/models.ts";
import { BEST, search, sortHits } from "../src/search.ts";

interface Question {
  id: string;
  question: string;
  /** Never used for improving the search. */
  kept: boolean;
  right: string[];
}

const { CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_AI_TOKEN, DATABASE_URL } = process.env;
const AI = {
  run: (model: string, input: object) =>
    fetch(`https://api.cloudflare.com/client/v4/accounts/${CLOUDFLARE_ACCOUNT_ID}/ai/run/${model}`, {
      method: "POST",
      headers: { authorization: `Bearer ${CLOUDFLARE_AI_TOKEN}`, "content-type": "application/json" },
      body: JSON.stringify(input),
    }),
};
const env = { AI, DATABASE_URL } as unknown as Env;
const db = new Database(env);
const models = new Models(env);
const questions: Question[] = JSON.parse(
  await readFile(join(import.meta.dirname, "../../evals/live-search.json"), "utf-8"),
);

const hash = (text: string) => createHash("sha256").update(text).digest("hex").slice(0, 12);
/** The place of the first right passage, counted from 1, or 0. */
const rank = (right: string[], hits: { text: string }[]) =>
  hits.findIndex(({ text }) => right.includes(hash(text))) + 1;

async function ask({ question, right }: Question): Promise<{ found: number; sorted: number }> {
  const words = await wordsFor(models, question, []);
  const query = { question, words, vectors: await models.embedQuestions([words, question]) };
  // Nobody has this id, so only the official texts are searched.
  const hits = await search(db, randomUUID(), query, { files: [], official: true });
  return { found: rank(right, hits), sorted: rank(right, await sortHits(models, words, hits)) };
}

const results = new Map<string, { found: number; sorted: number }>();
const queue = [...questions];
await Promise.all(
  Array.from({ length: 4 }, async () => {
    for (let next = queue.shift(); next; next = queue.shift()) results.set(next.id, await ask(next));
  }),
);

for (const kept of [false, true]) {
  const asked = questions.filter((question) => question.kept === kept);
  const count = (which: "found" | "sorted", most: number) =>
    asked.filter(({ id }) => {
      const place = results.get(id)?.[which] ?? 0;
      return place > 0 && place <= most;
    }).length;
  console.log(
    `${asked.length} questions ${kept ? "kept aside" : "used for improving the search"}: found ${count("found", 1000)}, ` +
      `first ${count("sorted", 1)}, among 3: ${count("sorted", 3)}, among ${BEST}: ${count("sorted", BEST)}`,
  );
  // The names of missed questions would invite to tune for them.
  const missed = asked.filter(({ id }) => !results.get(id)?.sorted).map(({ id }) => id);
  if (!kept && missed.length > 0) console.log(`  missed: ${missed.join(", ")}`);
}
