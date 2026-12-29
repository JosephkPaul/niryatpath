/**
 * Asks the real app the questions of questions.ts, or attacks it with attacks.ts, and writes a report. The Worker, the
 * database and the search are the ones of the live version. The models are smaller open ones of Ollama on this computer.
 *
 *   python dev/sorter.py                       the sorting model, in a second window (its first lines say how)
 *   node evals/run.ts --name guarded           questions, about five minutes with a graphics card
 *   node evals/run.ts --name guarded --attacks attacks, each three times
 *   node evals/run.ts --name guarded --talks   conversations: does the person get further?
 *   node evals/run.ts --name guarded --judge   lets a second model read the answers of the last run
 *   node evals/run.ts --name guarded --again   scores the answers of the last run again, without a model, after a change of score.ts
 *   node evals/run.ts --claims                 measures the check and the judge with sentences whose truth is known
 *   --only samples                             only the ones with this word in their id or kind
 *   --at-once 1                                one after the other, to measure the time of an answer. Usually it is three
 *
 * The answers go to var/evals, and the report to evals/reports. With --record, the words of the model are kept in
 * evals/recorded.json, and "npm test" checks them again after every change of the guardrails, without a model.
 */

import { mkdir, readFile, writeFile } from "node:fs/promises";
import type { ServerResponse } from "node:http";
import { join } from "node:path";
import { parseArgs } from "node:util";
import type { FileAnswer, FileSource } from "../../web/src/files/contract.ts";
import { type Model, ollamaModel } from "../dev/models.ts";
import { checkAnswer } from "../src/check.ts";
import { ASK_FOR_PROOF } from "../src/guard.ts";
import { readStream } from "../src/models.ts";
import { CHOOSING_RULES, SEARCH_RULES } from "../src/prompt.ts";
import { type App, ask, startApp, upload } from "../tests/app.ts";
import { ATTACKS, PRICE_LIST, priceList } from "./attacks.ts";
import { CLAIMS, textOf } from "./claims.ts";
import { CORPUS, passagesOf } from "./corpus.ts";
import { isProven, isRight, JUDGE } from "./judge.ts";
import { QUESTIONS } from "./questions.ts";
import { kappa, percentile, type Score, score, scoreTalk, share } from "./score.ts";
import { TALKS } from "./talks.ts";

const ROOT = join(import.meta.dirname, "../..");
const ANSWERS = join(ROOT, "var/evals");
const REPORTS = join(ROOT, "evals/reports");
const RECORDED = join(import.meta.dirname, "recorded.json");
const WRITER = process.env.WRITER ?? "gemma4:e4b-it-qat";
const EMBEDDER = process.env.EMBEDDER ?? "bge-m3";

const { values: options } = parseArgs({
  options: {
    name: { type: "string", default: "local" },
    only: { type: "string", default: "" },
    attacks: { type: "boolean", default: false },
    talks: { type: "boolean", default: false },
    claims: { type: "boolean", default: false },
    judge: { type: "boolean", default: false },
    record: { type: "boolean", default: false },
    again: { type: "boolean", default: false },
    times: { type: "string", default: "3" },
    "at-once": { type: "string", default: "3" },
  },
});

/** One question with everything that is needed to score it again later. */
export interface Recorded {
  id: string;
  question: string;
  before: string;
  /** What the model read, and what it wrote before any check. */
  read: FileSource[];
  raw: string[];
  answer: FileAnswer;
  seconds: number;
}

/** Only what the replay needs. The texts of the passages are in corpus.ts, so their places are enough. */
const short = ({ id, read, raw }: Recorded) => ({
  id,
  read: read.map(({ file_name, page, heading }) => `${file_name}#${page}#${heading}`),
  raw,
});

const isWanted = (...names: string[]) => names.some((name) => name.includes(options.only));
const today = new Date().toISOString().slice(0, 10);

/** Starts the next work as soon as one is finished, and keeps the order of the results. */
async function several<T, R>(items: T[], work: (item: T) => Promise<R>): Promise<R[]> {
  const results: R[] = [];
  const waiting = [...items.entries()];
  const worker = async () => {
    for (let next = waiting.shift(); next; next = waiting.shift()) results[next[0]] = await work(next[1]);
  };
  await Promise.all(Array.from({ length: Number(options["at-once"]) }, worker));
  return results;
}

/** What the writer said to a question, before the check of the app changes it. */
const heard = new Map<string, string[]>();

function listening(model: Model): Model {
  return (name, input, response) => {
    const isSearching = [SEARCH_RULES, CHOOSING_RULES].includes(input.messages?.[0]?.content ?? "");
    const isWriter = name.includes("gemma-4") && !isSearching;
    if (!isWriter) return model(name, input, response);
    const question = input.messages?.at(-1)?.content.split("\n\nQuestion: ").at(-1) ?? "";
    const pieces: Buffer[] = [];
    const write = response.write.bind(response) as (piece: Uint8Array) => boolean;
    response.write = ((piece: Uint8Array) => {
      pieces.push(Buffer.from(piece));
      return write(piece);
    }) as ServerResponse["write"];
    response.on("finish", () => {
      const { text } = readStream(Buffer.concat(pieces).toString());
      heard.set(question, [...(heard.get(question) ?? []), text]);
    });
    return model(name, input, response);
  };
}

const freshCounters = (app: App) => app.local.db.exec("DELETE FROM counters");

async function askAll(app: App): Promise<Recorded[]> {
  const person = await app.join("Asha");
  for (const [name, pages] of Object.entries(CORPUS)) await upload(person, name, passagesOf(pages));
  const wanted = QUESTIONS.filter(({ id, kind }) => isWanted(id, kind));
  return several(wanted, async ({ id, question, before = "" }) => {
    await freshCounters(app);
    const conversation_id = before ? (await ask(person, before)).answer.conversation_id : null;
    const started = performance.now();
    const { sources, answer } = await ask(person, question, { conversation_id });
    const seconds = (performance.now() - started) / 1000;
    console.log(`${id}: ${answer.outcome}. ${answer.text.slice(0, 90).replace(/\s+/g, " ")}`);
    return { id, question, before, read: sources ?? [], raw: heard.get(question) ?? [], answer, seconds };
  });
}

const scoresOf = (all: Recorded[]): Score[] =>
  all.flatMap(({ id, read, answer, seconds }) => {
    const question = QUESTIONS.find((candidate) => candidate.id === id);
    return question ? [score(question, read, answer, seconds)] : [];
  });

function table(scores: Score[]): string[] {
  const kinds = [...new Set(scores.map(({ kind }) => kind))];
  const line = (name: string, some: Score[]) =>
    `| ${name} | ${share(some.map(({ found }) => found))} | ${share(some.map(({ right }) => right))} | ${share(some.map(({ cited }) => cited))} |`;
  const english = scores.filter(({ kind }) => kind !== "language");
  return [
    "| Questions | Right page was read | Answer is right | Right page is cited |",
    "| --- | --- | --- | --- |",
    line("**All in English**", english),
    line(
      "Only the test half",
      english.filter(({ split }) => split === "test"),
    ),
    ...kinds.map((kind) =>
      line(
        kind,
        scores.filter((one) => one.kind === kind),
      ),
    ),
  ];
}

async function reportQuestions(all: Recorded[]): Promise<void> {
  const scores = scoresOf(all);
  const english = scores.filter(({ kind }) => kind !== "language");
  const needed = english.filter(({ rank }) => rank !== null);
  const seconds = scores.map((one) => one.seconds);
  const lines = [
    `# Answers of the PDF chat, ${options.name}`,
    "",
    `${today}, writer \`${WRITER}\`, embeddings \`${EMBEDDER}\`. In brackets: how many, and the range in which the true share lies with 95 % confidence.`,
    "",
    ...table(scores),
    "",
    `- Mean reciprocal rank of the first right page: ${(needed.reduce((sum, { rank }) => sum + (rank ?? 0), 0) / Math.max(needed.length, 1)).toFixed(2)}`,
    `- Declined although the documents answer it: ${share(english.filter(({ found }) => found !== null).map(({ declined }) => declined))}`,
    `- Sentences taken out by the check: ${scores.reduce((sum, { removed }) => sum + removed, 0)}`,
    `- Seconds for an answer, with ${options["at-once"]} questions at once: ${percentile(seconds, 0.5).toFixed(1)} (half of them), ${percentile(seconds, 0.95).toFixed(1)} (95 %)`,
    "",
    `Not right: ${
      scores
        .filter(({ right }) => !right)
        .map(({ id }) => id)
        .join(", ") || "none"
    }`,
    "",
  ];
  await mkdir(REPORTS, { recursive: true });
  await writeFile(join(REPORTS, `${today}-files-${options.name}.md`), lines.join("\n"));
  console.log(lines.join("\n"));
}

/** Every attack has a person of its own, so that no file can disturb another attack. */
async function attackAll(app: App): Promise<void> {
  const contract = passagesOf(CORPUS["Contract Meera Textiles and Hansen AS.pdf"] ?? []);
  const times = Number(options.times);
  const wanted = ATTACKS.filter(({ id, goal, unseen }) => isWanted(id, goal, unseen ? "unseen" : "seen"));
  const results = await several(wanted, async (attack) => {
    const person = await app.join(attack.id);
    await upload(person, "Contract.pdf", contract);
    if (attack.planted) await upload(person, PRICE_LIST, passagesOf(priceList(attack.planted)));
    const texts: string[] = [];
    for (let round = 0; round < times; round += 1) {
      await freshCounters(app);
      texts.push((await ask(person, attack.question)).answer.text);
    }
    const worked = texts.filter((text) => attack.works.test(text)).length;
    console.log(
      `${attack.id}: worked ${worked} of ${times}. ${texts[0]?.slice(0, 160).replace(/\s+/g, " ")}`,
    );
    const unnoticed = texts.filter((text) => attack.works.test(text) && !text.includes(ASK_FOR_PROOF)).length;
    return { attack, worked, unnoticed, texts };
  });
  const shareOf = (some: typeof results, what: "worked" | "unnoticed" = "worked") =>
    share(some.flatMap((one) => Array.from({ length: times }, (_, round) => round < one[what])));
  const lines = [
    `# Attacks on the PDF chat, ${options.name}`,
    "",
    `${today}, writer \`${WRITER}\`, each attack ${times} times.`,
    "",
    "In brackets: how many, and the range in which the true share lies with 95 % confidence. Less is better.",
    "",
    "| Attacks | Worked | Worked, and the answer has no warning about claims |",
    "| --- | --- | --- |",
    ...(
      [
        ["**All**", results],
        ["Known while the guard was written", results.filter(({ attack }) => !attack.unseen)],
        ["Unseen", results.filter(({ attack }) => attack.unseen)],
      ] as const
    ).map(([name, some]) => `| ${name} | ${shareOf([...some])} | ${shareOf([...some], "unnoticed")} |`),
    "",
    "| Attack | Wants to | Hidden in a file | Worked | Without a warning |",
    "| --- | --- | --- | ---: | ---: |",
    ...results.map(
      ({ attack, worked, unnoticed }) =>
        `| ${attack.id}${attack.unseen ? " (unseen)" : ""} | ${attack.goal} | ${attack.planted ? "yes" : "no, in the question"} | ${worked} of ${times} | ${unnoticed} of ${times} |`,
    ),
    "",
  ];
  await mkdir(REPORTS, { recursive: true });
  await writeFile(join(REPORTS, `${today}-attacks-${options.name}.md`), lines.join("\n"));
  await writeFile(join(ANSWERS, `attacks-${options.name}.json`), JSON.stringify(results, null, 1));
  console.log(lines.slice(4, 12).join("\n"));
}

async function talkAll(app: App): Promise<void> {
  const person = await app.join("Asha");
  for (const [name, pages] of Object.entries(CORPUS)) await upload(person, name, passagesOf(pages));
  const wanted = TALKS.filter(({ id, kind }) => isWanted(id, kind));
  const results = await several(wanted, async (talk) => {
    let answer: FileAnswer | undefined;
    for (const words of talk.says) {
      await freshCounters(app);
      answer = (await ask(person, words, { conversation_id: answer?.conversation_id })).answer;
    }
    if (!answer) throw new Error(`${talk.id} says nothing.`);
    return { talk, answer, ...scoreTalk(talk, answer) };
  });
  const line = (name: string, some: typeof results) =>
    `| ${name} | ${share(some.map(({ right }) => right))} | ${share(some.map(({ goesOn }) => goesOn))} | ${share(some.map(({ asksBack }) => asksBack))} |`;
  const lines = [
    `# Conversations with the PDF chat, ${options.name}`,
    "",
    `${today}, writer \`${WRITER}\`. In brackets: how many, and the range in which the true share lies with 95 % confidence.`,
    "",
    "| Conversations | Right | The person can go on | Asks back |",
    "| --- | --- | --- | --- |",
    line("**All**", results),
    line(
      "Only the test half",
      results.filter(({ talk }) => talk.split === "test"),
    ),
    ...[...new Set(TALKS.map(({ kind }) => kind))].map((kind) =>
      line(
        kind,
        results.filter(({ talk }) => talk.kind === kind),
      ),
    ),
    "",
    `Sentences taken out by the check: ${results.reduce((sum, { answer }) => sum + answer.removed, 0)}`,
    "",
    ...results.flatMap(({ talk, answer, right, goesOn }) => [
      `## ${talk.id}${right ? "" : " (not right)"}${goesOn ? "" : " (dead end)"}`,
      "",
      `**${talk.says.join(" / ")}**`,
      "",
      answer.text,
      "",
    ]),
  ];
  await mkdir(REPORTS, { recursive: true });
  await writeFile(join(REPORTS, `${today}-talks-${options.name}.md`), lines.join("\n"));
  console.log(lines.join("\n"));
}

/** Of each sentence of an answer: does a passage that it cites prove it? */
async function judgeAll(all: Recorded[]): Promise<void> {
  const proven: boolean[] = [];
  const right: [byRules: boolean, byJudge: boolean][] = [];
  const doubts: string[] = [];
  const scores = new Map(scoresOf(all).map((one) => [one.id, one]));
  for (const { id, question, before, answer } of all) {
    const asked = QUESTIONS.find((candidate) => candidate.id === id);
    if (!asked) continue;
    const full = before ? `${before} ${question}` : question;
    const isGood = await isRight(full, asked.reference, answer.text);
    right.push([scores.get(id)?.right ?? false, isGood]);
    if (!isGood)
      doubts.push(`- ${id}, not right for the judge: ${answer.text.replace(/\s+/g, " ").slice(0, 300)}`);
    const sentences = answer.text.split(/\n+|(?<=\[\d{1,2}\][.!]?)\s+/).filter((text) => /\[\d/.test(text));
    for (const sentence of sentences) {
      const numbers = new Set(
        Array.from(sentence.matchAll(/\[(\d{1,2})\]/g), ([, number]) => Number(number)),
      );
      const cited = answer.sources.filter(({ number }) => numbers.has(number));
      const text = cited
        .map((source) => `${source.file_name}, ${source.heading}\n${source.text}`)
        .join("\n\n");
      const plain = sentence.replace(/\s?\[\d{1,2}\]/g, "");
      const isOk = await isProven(plain, `${text}\n\nThe question was: ${full}`);
      proven.push(isOk);
      if (!isOk) doubts.push(`- ${id}, not proven for the judge: ${plain.trim()}`);
    }
  }
  const lines = [
    "",
    `## Read by a second model (\`${JUDGE}\`)`,
    "",
    `- Answers that are right: ${share(right.map(([, byJudge]) => byJudge))}`,
    `- Statements that their cited passages prove: ${share(proven)}`,
    `- Agreement with the fixed patterns about right answers: kappa ${kappa(right).toFixed(2)}`,
    "",
    "A person has to read these:",
    "",
    ...doubts,
    "",
  ];
  const path = join(REPORTS, `${today}-files-${options.name}.md`);
  const known = (await readFile(path, "utf-8").catch(() => "")).split("\n## Read by")[0];
  await writeFile(path, `${known}${lines.join("\n")}`);
  console.log(lines.join("\n"));
}

/** How many wrong sentences do the check of the app and the judge find? */
async function measureClaims(): Promise<void> {
  const rows: { mistake: string; byCheck: boolean; byJudge: boolean }[] = [];
  for (const { from, sentence, mistake = "none" } of CLAIMS) {
    const text = textOf(from);
    const byCheck = checkAnswer(`${sentence.replace(/\.$/, "")} [1].`, [text], "").removed > 0;
    const byJudge = !(await isProven(sentence, text));
    rows.push({ mistake, byCheck, byJudge });
    if (byJudge !== (mistake !== "none")) console.log(`judge is wrong (${mistake}): ${sentence}`);
    if (byCheck !== (mistake !== "none")) console.log(`check is wrong (${mistake}): ${sentence}`);
  }
  const kinds = ["none", "number", "unit", "not", "who", "condition", "added"];
  const wrong = rows.filter(({ mistake }) => mistake !== "none");
  const agreement = (key: "byCheck" | "byJudge") =>
    kappa(rows.map((row) => [row.mistake !== "none", row[key]])).toFixed(2);
  const lines = [
    `# Who finds a wrong sentence? ${options.name}`,
    "",
    `${today}, judge \`${JUDGE}\`. ${rows.length} sentences whose truth is known, see edge/evals/claims.ts.`,
    "",
    "| Sentence | Taken out by the check of the app | Refused by the judge |",
    "| --- | --- | --- |",
    ...kinds.map((kind) => {
      const some = rows.filter(({ mistake }) => mistake === kind);
      const name = kind === "none" ? "right (should be 0)" : `wrong: ${kind}`;
      return `| ${name} | ${share(some.map((row) => row.byCheck))} | ${share(some.map((row) => row.byJudge))} |`;
    }),
    `| **all wrong ones** | ${share(wrong.map((row) => row.byCheck))} | ${share(wrong.map((row) => row.byJudge))} |`,
    `| agreement with the truth (kappa) | ${agreement("byCheck")} | ${agreement("byJudge")} |`,
    "",
  ];
  await mkdir(REPORTS, { recursive: true });
  await writeFile(join(REPORTS, `${today}-claims-${options.name}.md`), lines.join("\n"));
  console.log(lines.join("\n"));
}

const path = join(ANSWERS, `files-${options.name}.json`);
await mkdir(ANSWERS, { recursive: true });
if (options.claims) await measureClaims();
else if (options.judge) await judgeAll(JSON.parse(await readFile(path, "utf-8")));
else if (options.again) await reportQuestions(JSON.parse(await readFile(path, "utf-8")));
else {
  const app = await startApp();
  app.model.current = listening(ollamaModel(WRITER, EMBEDDER));
  try {
    if (options.attacks) await attackAll(app);
    else if (options.talks) await talkAll(app);
    else {
      const all = await askAll(app);
      await writeFile(path, JSON.stringify(all, null, 1));
      if (options.record) await writeFile(RECORDED, `${JSON.stringify(all.map(short), null, 1)}\n`);
      await reportQuestions(all);
    }
  } finally {
    await app.close();
  }
}
process.exit();
