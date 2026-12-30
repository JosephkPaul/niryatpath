/**
 * How good is the writer of the live version when it always gets the same passages? So only the writer differs when another model
 * answers the same questions. No search runs, and nothing is saved: it only reads the official texts and prints the answers.
 *
 * evals/new-questions.json has the questions and the hashes of the passages in their order. "live-evaluate.yml" runs it with its
 * option "writer". One question takes about 35 of the 10,000 free units of a day.
 *
 *   node dev/ask-writer.ts [how many questions]
 */

import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { isNothing, judge } from "../src/ask.ts";
import { Database, sql } from "../src/db.ts";
import { guarded } from "../src/guard.ts";
import { within } from "../src/http.ts";
import { readStream, writingUnits } from "../src/models.ts";
import { factMessages } from "../src/prompt.ts";
import type { Hit } from "../src/search.ts";
import { env, models } from "./check-models.ts";

interface Asked {
  id: string;
  question: string;
  passages: string[];
}

/** People need the rest of the day's units. */
const MOST_UNITS = 4500;

const hash = (text: string) => createHash("sha256").update(text).digest("hex").slice(0, 12);
const file = join(import.meta.dirname, "../../evals/new-questions.json");
const questions: Asked[] = JSON.parse(await readFile(file, "utf-8"));
const queue = questions.slice(0, Number(process.argv[2] ?? questions.length));

const wanted = [...new Set(queue.flatMap(({ passages }) => passages))];
// Nobody has this id, so only the official texts can be read.
const rows = await new Database(env).rows<Hit>(
  randomUUID(),
  sql`SELECT p.file_id, files.name AS file_name, p.page, p.heading, p.text, p.boxes, p.scanned, false AS is_named,
      files.url || p.place AS url, left(following.text, 400) AS next
    FROM file_passages p JOIN files ON files.id = p.file_id AND files.owner_id IS NULL AND files.status = 'ready'
      LEFT JOIN file_passages following ON following.file_id = p.file_id AND following.position = p.position + 1
    WHERE left(encode(sha256(convert_to(p.text, 'UTF8')), 'hex'), 12) = ANY (${wanted}::text[])
    ORDER BY p.file_id, p.position`,
);
const found = new Map(rows.map((row) => [hash(row.text), row]));
const missing = wanted.filter((one) => !found.has(one)).length;
console.log(`${queue.length} questions, ${wanted.length} passages, ${missing} of them missing`);
if (missing > 0) throw new Error("The texts have changed, so the result would not be comparable.");

let spent = 0;

/** Where does a slow answer hang: before its first word, or in the middle? */
async function timed(stream: ReadableStream<Uint8Array>, started: number) {
  const now = () => Number(((performance.now() - started) / 1000).toFixed(1));
  const accepted = now();
  const decoder = new TextDecoder();
  let [raw, first, last, silence] = ["", 0, accepted, 0];
  for await (const chunk of stream) {
    raw += decoder.decode(chunk, { stream: true });
    first ||= now();
    silence = Math.max(silence, now() - last);
    last = now();
  }
  return { raw, accepted, first, silence: Number(silence.toFixed(1)), end: now() };
}

async function answer({ id, question, passages }: Asked): Promise<void> {
  const started = performance.now();
  const read = passages.map((one) => guarded(found.get(one) as Hit));
  const messages = factMessages(
    question,
    read.map((one) => one.read),
    [],
  );
  const { raw, ...times } = await within(100, timed(await models.write(messages), started), "The writer");
  const { text, isComplete, usage } = readStream(raw);
  const units = Math.round(writingUnits(usage?.prompt_tokens ?? 0, usage?.completion_tokens ?? 0));
  spent += units || 40;
  const shown = judge({ facts: text, advice: "", isComplete }, { question, before: [], passages: read });
  const isShown = !isNothing(text) && shown.outcome === "answered";
  console.log(
    `ANSWER ${JSON.stringify({ id, text, shown: isShown ? shown.text : "", isComplete, units, ...times })}`,
  );
}

/** Three questions at once: quick enough for ten minutes, and the writer still has time for people. */
await Promise.all(
  Array.from({ length: 3 }, async () => {
    for (let next = queue.shift(); next && spent < MOST_UNITS; next = queue.shift()) {
      const { id } = next;
      // One failed question must not cost the answers of the others.
      await answer(next).catch((error) => console.log(`FAILED ${id} ${error}`));
    }
  }),
);
console.log(`Units of the writer: ${Math.round(spent)}, questions left: ${queue.length}`);
process.exit();
