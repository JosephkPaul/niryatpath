/**
 * Does the writer of the live version still give the weak answers that people got? A small model on a laptop reads tables worse,
 * so it cannot tell. Each question of evals/weak-answers.json is asked several times, always with the same passages. A question
 * with `facts` asks for the advice. It only reads, and "live-evaluate.yml" runs it with its option "weak".
 *
 *   node dev/ask-again.ts [how often]     a question takes about 35 of the 10,000 free units of a day, and advice about 10
 */

import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { counters } from "../src/budget.ts";
import { Database, sql } from "../src/db.ts";
import { guarded } from "../src/guard.ts";
import { adviceMessages, factMessages } from "../src/prompt.ts";
import type { Hit } from "../src/search.ts";
import { env, models } from "./check-models.ts";

interface Weak {
  id: string;
  question: string;
  /** The hashes of the passages in their order, for the facts. */
  passages?: string[];
  facts?: string;
  /** A pattern for the whole answer: ^ is its beginning. */
  says?: string;
  /** A pattern for each line. */
  never?: string;
}

/** People need the rest of the day's units. */
const MOST_USED = 5000;

const hash = (text: string) => createHash("sha256").update(text).digest("hex").slice(0, 12);
const file = join(import.meta.dirname, "../../evals/weak-answers.json");
const questions: Weak[] = JSON.parse(await readFile(file, "utf-8"));
const times = Number(process.argv[2] ?? 4);

const db = new Database(env);
const { name, since } = counters.asking();
const [used] = await db.rows<{ value: number }>(
  null,
  sql`SELECT value FROM counters WHERE name = ${name} AND since = ${since}::timestamptz`,
);
if (Number(used?.value ?? 0) > MOST_USED) throw new Error("People need the rest of the units today.");

const wanted = [...new Set(questions.flatMap(({ passages }) => passages ?? []))];
// Nobody has this id, so only the official texts can be read.
const rows = await db.rows<Hit>(
  randomUUID(),
  sql`SELECT p.file_id, files.name AS file_name, p.page, p.heading, p.text, p.boxes, p.scanned, false AS is_named,
      files.url || p.place AS url, left(following.text, 400) AS next
    FROM file_passages p JOIN files ON files.id = p.file_id AND files.owner_id IS NULL AND files.status = 'ready'
      LEFT JOIN file_passages following ON following.file_id = p.file_id AND following.position = p.position + 1
    WHERE left(encode(sha256(convert_to(p.text, 'UTF8')), 'hex'), 12) = ANY (${wanted}::text[])`,
);
const found = new Map(rows.map((row) => [hash(row.text), guarded(row).read]));
const missing = wanted.filter((one) => !found.has(one));
if (missing.length > 0) throw new Error(`The texts have changed: ${missing.join(", ")}`);

const good = new Map<string, number>();
let spent = 0;

async function askOnce({ id, question, passages = [], facts, says, never }: Weak): Promise<void> {
  const messages = facts
    ? adviceMessages(question, facts, [])
    : factMessages(
        question,
        passages.map((one) => found.get(one) as Hit),
        [],
      );
  const { text, units } = await models.write(messages);
  spent += units;
  const isGood =
    (!says || new RegExp(says, "i").test(text.trim())) && !(never && new RegExp(never, "im").test(text));
  good.set(id, (good.get(id) ?? 0) + Number(isGood));
  console.log(`\n${isGood ? "good" : "WEAK"} ${id}\n${text.trim()}`);
}

const queue = Array.from({ length: times }, () => questions).flat();
await Promise.all(
  Array.from({ length: 4 }, async () => {
    for (let next = queue.shift(); next; next = queue.shift()) await askOnce(next);
  }),
);
console.log(`\nGood answers of ${times}, ${Math.round(spent)} units:`);
for (const { id } of questions) console.log(`${id}: ${good.get(id)}`);
