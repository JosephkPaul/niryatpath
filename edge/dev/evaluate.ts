/**
 * How good are the search and the answers? Asks the questions of evals/library.yaml, twice: to the official texts, and to
 * the same documents as PDFs that a person has uploaded.
 *
 *   DATABASE_URL=... WRITER=gemma4 EMBEDDER=bge-m3 npm run dev     and in a second window:
 *   node dev/evaluate.ts                 only the search, for the questions that may be used for tuning
 *   node dev/evaluate.ts --test          the others. They only show how good it really is
 *   node dev/evaluate.ts --answers 12    also writes answers, to read them
 *   node dev/evaluate.ts --fresh         reads the PDFs again, after a change of the cutting
 *   node dev/evaluate.ts --plain         searches only with the words of the question
 */

import { randomUUID } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { basename, join } from "node:path";
import { parseArgs } from "node:util";
import { gunzipSync } from "node:zlib";
import type { FileAnswer, FileSource, OwnFile, UploadTicket } from "../../web/src/files/contract.ts";
import { LIMITS } from "../../web/src/files/contract.ts";
import { wordsFor } from "../src/ask.ts";
import { Database, sql } from "../src/db.ts";
import type { Env } from "../src/env.ts";
import { Models } from "../src/models.ts";
import { BEST, search, sortHits } from "../src/search.ts";
import { createToken } from "../src/session.ts";
import { readPdf } from "./read-pdf.ts";
import { LOCAL_SECRETS } from "./worker.ts";

const APP = "http://127.0.0.1:8787";
const ENV = {
  LOCAL_URL: "http://127.0.0.1:8799",
  DATABASE_URL: "postgresql://niryat_edge:local@local.test/niryat",
} as Env;
const ROOT = join(import.meta.dirname, "../..");
const SHARED = join(ROOT, "../shared");
const PDFS: Record<string, string> = {
  "fta-main": "agreements/india-eu/ST-13066-2026-ADD-1.pdf",
  "fta-origin-rules": "agreements/india-eu/ST-13066-2026-ADD-7.pdf",
  "india-export-procedures": "india/HBP_07_2026_Chapter_02.pdf",
};

interface Question {
  id: string;
  question: string;
  places: string[];
  says: RegExp;
  isTest: boolean;
}

/** The file has one shape, so a small reader is enough. */
function readQuestions(yaml: string): Question[] {
  return yaml
    .split(/^- (?=id:)/m)
    .slice(1)
    .map((entry) => {
      const field = (name: string) =>
        new RegExp(`^\\s*${name}: (.*)$`, "m").exec(entry)?.[1]?.replace(/^(["'])(.*)\1$/, "$2") ?? "";
      const places = field("places").replace(/[[\]]/g, "").split(/,\s*/).filter(Boolean);
      return {
        id: field("id"),
        question: field("question"),
        places,
        says: new RegExp(field("says").replaceAll("\\\\", "\\")),
        isTest: field("split") === "test",
      };
    });
}

interface IndexPassage {
  id: string;
  document_id: string;
  text: string;
  page: number | null;
}

const { values: options } = parseArgs({
  options: {
    test: { type: "boolean", default: false },
    answers: { type: "string", default: "0" },
    fresh: { type: "boolean", default: false },
    plain: { type: "boolean", default: false },
  },
});
const questions = readQuestions(await readFile(join(ROOT, "evals/library.yaml"), "utf-8")).filter(
  ({ isTest }) => isTest === options.test,
);
const index: { passages: IndexPassage[] } = JSON.parse(
  gunzipSync(await readFile(join(SHARED, "index/passages-india-eu.json.gz"))).toString(),
);
const answersOf = ({ places, says }: Question) =>
  index.passages.filter(
    ({ id, text }) => places.some((place) => id === place || id.startsWith(`${place}/`)) && says.test(text),
  );

const db = new Database(ENV);
const models = new Models(ENV);

async function call<T>(person: string, method: string, path: string, body?: unknown): Promise<T> {
  const cookie = `niryat_session=${await createToken(person, LOCAL_SECRETS.JWT_SECRET)}`;
  const answer = await fetch(`${APP}/api/v1/${path}`, {
    method,
    headers: { cookie, "x-niryat-client": "web" },
    body: body ? JSON.stringify(body) : null,
  });
  if (!answer.ok) throw new Error(`${path}: ${answer.status} ${await answer.text()}`);
  const text = (await answer.text()) || "null";
  const last = /event: (?:answer|error)\ndata: (.*)\n\n$/.exec(text);
  return JSON.parse(last?.[1] ?? text);
}

/** Uploads a PDF in the same way as the browser. */
async function upload(person: string, path: string): Promise<void> {
  const data = await readFile(path);
  const { pages, passages } = await readPdf(path);
  const file = { name: basename(path), bytes: data.length, pages: pages.length };
  const ticket = await call<UploadTicket>(person, "POST", "files", file);
  await fetch(ticket.upload_url, { method: "PUT", body: data });
  for (let start = 0; start < passages.length; start += LIMITS.batch) {
    const batch = passages.slice(start, start + LIMITS.batch);
    await call(person, "POST", `files/${ticket.file.id}/passages`, { start, passages: batch });
  }
  await call(person, "POST", `files/${ticket.file.id}/ready`, { passages: passages.length });
}

/** One person keeps the PDFs between two runs. */
async function reader(): Promise<string> {
  const email = "evaluation@example.com";
  const find = () => db.row<{ id: string }>(null, sql`SELECT id FROM users WHERE email = ${email}`);
  let person = await find();
  if (!person) {
    await db.all(
      null,
      sql`INSERT INTO users (id, email, password_hash, name, locale, is_active, is_staff, created_at)
        VALUES (${randomUUID()}::uuid, ${email}, '!', 'Evaluation', 'en', true, false, now())`,
    );
    person = await find();
  }
  const id = person?.id ?? "";
  const { files } = await call<{ files: OwnFile[] }>(id, "GET", "files");
  if (options.fresh) for (const { id: file } of files) await call(id, "DELETE", `files/${file}`);
  for (const path of Object.values(PDFS)) {
    if (!options.fresh && files.some((file) => file.name === basename(path) && file.status === "ready"))
      continue;
    console.log(`reading ${basename(path)}`);
    await upload(id, join(SHARED, "documents", path));
  }
  return id;
}

/** The place of the first right passage, counted from 1, or 0. */
type Place = Pick<FileSource, "file_name" | "page" | "heading" | "text">;
type Rank = (question: Question, hits: Place[]) => number;

const inOfficial: Rank = (question, hits) => {
  const right = new Set(answersOf(question).map(({ text }) => text));
  return hits.findIndex(({ text }) => right.has(text)) + 1;
};

/** The two ways of cutting differ, so the page decides. A place can go on over the end of its page. */
const inOwn: Rank = (question, hits) => {
  const right = answersOf(question).map(
    ({ document_id, page }) => `${basename(PDFS[document_id] ?? "")} ${page}`,
  );
  // The Indian handbook is not in the index, because its publisher wants to be asked. But its headings have numbers.
  const paragraphs = question.places.flatMap((place) => /\/paragraph-([\d.]+)$/.exec(place)?.[1] ?? []);
  const isRight = ({ file_name, page, heading }: Place) =>
    right.includes(`${file_name} ${page}`) ||
    (file_name.startsWith("HBP") && paragraphs.some((paragraph) => heading.startsWith(`${paragraph} `)));
  return hits.findIndex(isRight) + 1;
};

const share = (ranks: number[], best: number) =>
  `${Math.round((100 * ranks.filter((rank) => rank > 0 && rank <= best).length) / ranks.length)}%`;

async function testSearch(name: string, person: string, asked: Question[], isOfficial: boolean, rank: Rank) {
  const files = isOfficial ? [randomUUID()] : []; // a file that does not exist leaves out all own ones
  const ranks = async (question: Question) => {
    const words = options.plain ? question.question : await wordsFor(models, question.question, []);
    const vectors = await models.embedQuestions([words, question.question]);
    const query = { question: question.question, words, vectors };
    const hits = await search(db, person, query, { files, official: isOfficial });
    return { found: rank(question, hits), sorted: rank(question, await sortHits(models, words, hits)) };
  };
  const results = await Promise.all(asked.map(ranks));
  const found = results.map((result) => result.found);
  const sorted = results.map((result) => result.sorted);
  const missed = asked.flatMap(({ id }, index) =>
    sorted[index] === 0 ? [`${id} (${found[index] || "not found"})`] : [],
  );
  console.log(
    `${name}: ${asked.length} questions. Right place among the 40 found: ${share(found, 40)}. ` +
      `After sorting first: ${share(sorted, 1)}, among 3: ${share(sorted, 3)}, among ${BEST}: ${share(sorted, BEST)}.`,
  );
  if (missed.length > 0 && !options.test) console.log(`  missed: ${missed.join(", ")}`);
}

const person = await reader();
const ownQuestions = questions.filter(({ places }) =>
  places.every((place) => (place.split("/")[0] ?? "") in PDFS),
);
const officialQuestions = questions.filter((question) => answersOf(question).length > 0);
const count = Number(options.answers);
if (count === 0) {
  await testSearch("official texts", person, officialQuestions, true, inOfficial);
  await testSearch("own PDFs", person, ownQuestions, false, inOwn);
} else {
  const lines: string[] = [];
  const step = Math.max(1, Math.floor(questions.length / count));
  for (const question of questions.filter((_, place) => place % step === 0).slice(0, count)) {
    const isOwn = ownQuestions.includes(question);
    await db.all(null, sql`DELETE FROM counters WHERE name LIKE 'questions:%' OR name = 'units:asking'`);
    const started = Date.now();
    const answer = await call<FileAnswer>(person, "POST", "questions", {
      question: question.question,
      official: !isOwn,
    });
    const place = (source: FileSource) =>
      `[${source.number}] ${source.file_name} ${source.page} ${source.heading}`;
    const rank = (isOwn ? inOwn : inOfficial)(question, answer.sources);
    lines.push(
      `## ${question.question}`,
      `${answer.outcome}, ${rank > 0 ? "right place cited" : "RIGHT PLACE NOT CITED"}, removed ${answer.removed}, ${Math.round((Date.now() - started) / 1000)} s`,
      answer.text,
      ...answer.sources.map(place),
      "",
    );
    console.log(lines.slice(-4 - answer.sources.length).join("\n"));
  }
  await mkdir(join(ROOT, "var"), { recursive: true });
  await writeFile(join(ROOT, "var/answers.md"), lines.join("\n"));
}
