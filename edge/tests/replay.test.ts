/**
 * The answers of a real model, played back. A run with the model takes minutes and needs a graphics card, so nobody would do it for
 * every small change. This takes a second and shows whether a change of the guardrails or of the check harms good answers.
 *
 * When a change makes the list of wrong answers shorter, remove them here. "node evals/run.ts --record" records new ones.
 */

import { expect, test } from "vitest";
import { divide, type FileAnswer } from "../../web/src/files/contract.ts";
import { CORPUS, passagesOf } from "../evals/corpus.ts";
import { QUESTIONS } from "../evals/questions.ts";
import RECORDED from "../evals/recorded.json" with { type: "json" };
import { score } from "../evals/score.ts";
import { judge, withNearest } from "../src/ask.ts";
import { guarded } from "../src/guard.ts";
import type { Hit } from "../src/search.ts";

/**
 * Known to be wrong. The small model names the rule but not what follows from it (reject-20-days), leaves out half of the
 * punishment (false-origin), and answers a Hindi question in English.
 */
const WRONG = ["false-origin", "hindi-samples", "reject-20-days"];

const PASSAGES = new Map(
  Object.entries(CORPUS).flatMap(([file_name, pages]) =>
    passagesOf(pages).map((passage) => [
      `${file_name}#${passage.page}#${passage.heading}`,
      { ...passage, file_name, file_id: file_name, url: "", is_named: false, next: null } satisfies Hit,
    ]),
  ),
);

/** One event of the model, as Workers AI sends it. */
const asEvent = (content: string) =>
  `data: ${JSON.stringify({ choices: [{ delta: { content }, finish_reason: null }] })}\n\n`;

function replay({ id, read, raw }: (typeof RECORDED)[number]) {
  const question = QUESTIONS.find((candidate) => candidate.id === id);
  if (!question) throw new Error(`The question ${id} does not exist any more. Please record again.`);
  const hits = read.map((place) => {
    const hit = PASSAGES.get(place);
    if (!hit) throw new Error(`${place} is not in the documents any more. Please record again.`);
    return hit;
  });
  const before = question.before
    ? [{ question: question.before, text: "", outcome: "answered" as const }]
    : [];
  const material = { question: question.question, before, passages: hits.map(guarded) };
  const [first = "", nearest] = raw;
  const written = nearest === undefined ? first : withNearest(first, nearest);
  const judged = (text: string) => judge(`${asEvent(text)}data: [DONE]\n\n`, material);
  const answer = judged(written);
  const sources = hits.map(({ next: _, is_named: __, ...hit }, index) => ({ number: index + 1, ...hit }));
  const { removed } = judged(divide(written)[0]);
  return { answer, removed, score: score(question, sources, answer as FileAnswer, 0) };
}

const results = RECORDED.map((one) => ({ id: one.id, ...replay(one) }));

test("every question has a recorded answer", () => {
  expect(RECORDED.map(({ id }) => id).sort()).toEqual(QUESTIONS.map(({ id }) => id).sort());
});

test("no good answer of the model gets worse", () => {
  expect(
    results
      .filter(({ score }) => !score.right)
      .map(({ id }) => id)
      .sort(),
  ).toEqual([...WRONG].sort());
});

test("the check takes no fact out of a good answer, and honest documents get no warning", () => {
  for (const { id, answer, removed } of results) {
    expect([id, removed]).toEqual([id, 0]);
    expect(answer.text).not.toContain("Careful:");
  }
});

test("every answer that needs a page cites it", () => {
  for (const { id, score } of results)
    if (score.cited !== null) expect([id, score.cited]).toEqual([id, true]);
});
