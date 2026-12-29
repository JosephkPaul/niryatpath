/**
 * How good is the search with the models of the live version? evaluate.ts needs the documents and open models on a laptop. This
 * one asks the database and the models that people use. It only reads. "live-evaluate.yml" runs it, because the keys are there.
 *
 * evals/live-search.json has the questions, and for each one the hashes of the official passages that answer it.
 *
 *   node dev/evaluate-live.ts --answers   the 46 questions kept aside, with the writer: is the answer right, and does it cite the right
 *                                         passage? evals/live-answers.json says what a right answer has to contain
 */

import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { parseArgs } from "node:util";
import { type Facts, percentile, saysFacts, share } from "../evals/score.ts";
import { isNothing, judge, wordsFor } from "../src/ask.ts";
import { Database } from "../src/db.ts";
import { guarded } from "../src/guard.ts";
import { LONGEST_ANSWER, readStream, writingUnits } from "../src/models.ts";
import { factMessages } from "../src/prompt.ts";
import { BEST, type Hit, search, sortHits } from "../src/search.ts";
import { env, models } from "./check-models.ts";

interface Question {
  id: string;
  question: string;
  /** Never used for improving the search. */
  kept: boolean;
  right: string[];
}

const { values: options } = parseArgs({ options: { answers: { type: "boolean", default: false } } });
const db = new Database(env);
const read = async (name: string) =>
  JSON.parse(await readFile(join(import.meta.dirname, "../../evals", name), "utf-8"));
const questions: Question[] = await read("live-search.json");
const facts: Record<string, Facts> = await read("live-answers.json");

const hash = (text: string) => createHash("sha256").update(text).digest("hex").slice(0, 12);
/** The place of the first right passage, counted from 1, or 0. */
const rank = (right: string[], hits: { text: string }[]) =>
  hits.findIndex(({ text }) => right.includes(hash(text))) + 1;

/** The best passages, as the app finds them. */
async function find({ question, right }: Question): Promise<{ found: number; best: Hit[] }> {
  const words = await wordsFor(models, question, []);
  const query = { question, words, vectors: await models.embedQuestions([words, question]) };
  // Nobody has this id, so only the official texts are searched.
  const hits = await search(db, randomUUID(), query, { files: [], official: true });
  return { found: rank(right, hits), best: await sortHits(models, query, hits) };
}

/** Asks four questions at once. */
async function each<T>(asked: Question[], work: (question: Question) => Promise<T>): Promise<Map<string, T>> {
  const results = new Map<string, T>();
  const queue = [...asked];
  const worker = async () => {
    for (let next = queue.shift(); next; next = queue.shift()) results.set(next.id, await work(next));
  };
  await Promise.all(Array.from({ length: 4 }, worker));
  return results;
}

/** Only the facts: the advice has no pattern, and would cost units. */
async function measureAnswers(): Promise<void> {
  const kept = questions.filter((question) => question.kept);
  const answers = await each(kept, async (asked) => {
    const started = performance.now();
    const { best } = await find(asked);
    const passages = best.map(guarded);
    const messages = factMessages(
      asked.question,
      passages.map((passage) => passage.read),
      [],
    );
    const raw = await new Response(await models.write(messages, LONGEST_ANSWER)).text();
    const { text, isComplete, usage } = readStream(raw);
    const answer = judge({ facts: text, advice: "", isComplete }, { ...asked, before: [], passages });
    return {
      hasRead: rank(asked.right, best) > 0,
      isRight: !isNothing(text) && saysFacts(answer.text, facts[asked.id] ?? { says: [] }),
      isCited: rank(asked.right, answer.sources) > 0,
      hasDeclined: isNothing(text),
      seconds: (performance.now() - started) / 1000,
      units: writingUnits(usage?.prompt_tokens ?? 0, usage?.completion_tokens ?? 0),
    };
  });
  const all = [...answers.values()];
  const seconds = all.map((one) => one.seconds);
  console.log(`Right passage was read: ${share(all.map(({ hasRead }) => hasRead))}`);
  console.log(`Right answer: ${share(all.map(({ isRight }) => isRight))}`);
  console.log(
    `Right answer that cites the right passage: ${share(all.map(({ isRight, isCited }) => isRight && isCited))}`,
  );
  console.log(`"Not in the files": ${share(all.map(({ hasDeclined }) => hasDeclined))}`);
  console.log(
    `  although the right passage was read: ${share(all.map(({ hasDeclined, hasRead }) => hasDeclined && hasRead))}`,
  );
  console.log(
    `Seconds until the facts are complete: ${percentile(seconds, 0.5).toFixed(1)} (half), ${percentile(seconds, 0.95).toFixed(1)} (95 %)`,
  );
  console.log(
    `Units of the writer for the facts: ${(all.reduce((sum, { units }) => sum + units, 0) / all.length).toFixed(1)} a question`,
  );
}

if (options.answers) {
  await measureAnswers();
  process.exit();
}

const results = await each(questions, async (question) => {
  const { found, best } = await find(question);
  return { found, sorted: rank(question.right, best) };
});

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
