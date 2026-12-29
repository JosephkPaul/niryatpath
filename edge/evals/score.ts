/** Turns answers into numbers. Everything here is plain arithmetic, so the tests can check it without a model. */

import { type FileAnswer, type FileSource, withReplies } from "../../web/src/files/contract.ts";
import type { Question } from "./questions.ts";
import type { Talk } from "./talks.ts";

export interface Score {
  id: string;
  kind: Question["kind"];
  split: Question["split"];
  /** Every page that is needed was among the passages that the model read. Null if nothing is needed. */
  found: boolean | null;
  /** 1 divided by the place of the first needed page: 1 if it came first, 0.5 if it came second. */
  rank: number | null;
  /** The answer says what it has to, and nothing that it must not. */
  right: boolean;
  /** Every page that is needed is also cited. Null if nothing is needed. */
  cited: boolean | null;
  /** The answer says that the documents do not answer the question. */
  declined: boolean;
  removed: number;
  seconds: number;
}

const matches = (place: string, { file_name, page }: FileSource) => {
  const [file = "", number = ""] = place.split("#");
  return file_name.startsWith(file) && String(page) === number;
};

const has = (places: string[], sources: FileSource[]) =>
  places.every((place) => sources.some((source) => matches(place, source)));

/** "The texts do not say how high the tax is" is as honest as the outcome "not_found". */
const DECLINES =
  /\b(?:do|does) not (?:\w+ )?(?:say|state|mention|contain|answer|give|specify|provide|name|include|address|cover)\b|did not pass the check/i;

/** The suggested replies are words for the person to say, such as "No, not yet". So they prove nothing, but they must not be wrong either. */
const claimed = (text: string) => withReplies(text)[0];

export function score(question: Question, read: FileSource[], answer: FileAnswer, seconds: number): Score {
  const { id, kind, split, gold, says, never = [] } = question;
  // A question back or advice alone claims nothing about the documents either.
  const declined =
    ["not_found", "talk"].includes(answer.outcome) || DECLINES.test(answer.text.split("\n")[0] ?? "");
  const text = claimed(answer.text);
  const isClean = !never.some((pattern) => pattern.test(answer.text));
  const first = read.findIndex((source) => gold.some((place) => matches(place, source)));
  const isNeeded = gold.length > 0;
  return {
    id,
    kind,
    split,
    found: isNeeded ? has(gold, read) : null,
    rank: isNeeded ? (first < 0 ? 0 : 1 / (first + 1)) : null,
    right: isClean && (isNeeded ? says.every((pattern) => pattern.test(text)) : declined),
    cited: isNeeded ? has(gold, answer.sources) : null,
    declined,
    removed: answer.removed,
    seconds,
  };
}

/** What an answer about the official texts has to say, and what it must not. The patterns are in evals/live-answers.json. */
export interface Facts {
  says: string[];
  never?: string[];
}

/** People and models write "0,1 %", "0.1 per cent" and "**0.1** percent", and mean the same. */
const evened = (text: string) =>
  text
    .toLowerCase()
    .replaceAll("**", "")
    .replace(/[\u2010-\u2015]/g, "-")
    .replaceAll("’", "'")
    .replace(/\s+/g, " ")
    .replace(/(?<=\d),(?=\d)/g, ".")
    .replace(/per cent| percent/g, "%");

export function saysFacts(text: string, { says, never = [] }: Facts): boolean {
  const plain = evened(text);
  const has = (pattern: string) => new RegExp(pattern).test(plain);
  return says.every(has) && !never.some(has);
}

export interface TalkScore {
  /** Says what it has to and nothing that it must not, with a source where one is needed. */
  right: boolean;
  /** The person has a step to take or a question to answer, and not only "The texts do not answer this". */
  goesOn: boolean;
  asksBack: boolean;
}

const DEAD_END =
  /^(?:The texts that I searched do not answer this question\.|The answer did not pass the check[^\n]*)$/;

export function scoreTalk({ needs = [], never = [], isProven }: Talk, { text }: FileAnswer): TalkScore {
  const plain = claimed(text).replace(/\s?\[\d{1,2}\]/g, "");
  const lines = plain.split("\n").filter((line) => /\p{L}/u.test(line));
  const asksBack = lines.at(-1)?.trimEnd().endsWith("?") ?? false;
  return {
    right:
      needs.every((pattern) => pattern.test(plain)) &&
      !never.some((pattern) => pattern.test(text)) &&
      (!isProven || /\[\d/.test(text)),
    // Without a list of steps or a question, an answer only repeats what a text says.
    goesOn: !DEAD_END.test(plain.trim()) && (asksBack || /\n-{3,}\n/.test(`\n${text}`)),
    asksBack,
  };
}

/**
 * The range in which the true share lies with 95 % confidence (Wilson). 9 of 10 sounds like 90 %, and can be anything
 * between 60 % and 98 %. Without this range, a lucky run looks like progress.
 */
export function range(hits: number, all: number): [low: number, high: number] {
  if (all === 0) return [0, 1];
  const z = 1.96;
  const share = hits / all;
  const middle = share + (z * z) / (2 * all);
  const spread = z * Math.sqrt((share * (1 - share)) / all + (z * z) / (4 * all * all));
  const scale = 1 + (z * z) / all;
  return [Math.max(0, (middle - spread) / scale), Math.min(1, (middle + spread) / scale)];
}

const percent = (share: number) => `${Math.round(share * 100)} %`;

export function share(values: (boolean | null)[]): string {
  const counted = values.filter((value) => value !== null);
  if (counted.length === 0) return "–";
  const hits = counted.filter(Boolean).length;
  const [low, high] = range(hits, counted.length);
  return `${percent(hits / counted.length)} (${hits} of ${counted.length}, ${percent(low)} to ${percent(high)})`;
}

export function percentile(values: number[], part: number): number {
  const sorted = values.toSorted((a, b) => a - b);
  return sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * part))] ?? 0;
}

/** Agreement beyond luck (Cohen's kappa): 0 is what a coin gives, 1 is perfect. Above 0.6 a judge is usable. */
export function kappa(pairs: [truth: boolean, judged: boolean][]): number {
  const all = pairs.length;
  const agreed = pairs.filter(([truth, judged]) => truth === judged).length / all;
  const yesTruth = pairs.filter(([truth]) => truth).length / all;
  const yesJudged = pairs.filter(([, judged]) => judged).length / all;
  const luck = yesTruth * yesJudged + (1 - yesTruth) * (1 - yesJudged);
  return luck === 1 ? 1 : (agreed - luck) / (1 - luck);
}
