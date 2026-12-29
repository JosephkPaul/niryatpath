/** The measuring tool needs tests as well. A mistake here would make a bad change look good. */

import { describe, expect, test } from "vitest";
import type { FileAnswer, FileSource } from "../../web/src/files/contract.ts";
import type { Question } from "../evals/questions.ts";
import { kappa, percentile, range, score, scoreTalk, share } from "../evals/score.ts";
import type { Talk } from "../evals/talks.ts";

const source = (file_name: string, page: number) => ({ file_name, page }) as FileSource;
const answer = (text: string, sources: FileSource[] = [], outcome: FileAnswer["outcome"] = "answered") =>
  ({ text, sources, outcome, removed: 0 }) as FileAnswer;
const question = {
  id: "keep",
  kind: "fact",
  split: "dev",
  question: "How long?",
  reference: "Five years.",
  gold: ["Guide#2"],
  says: [/five years/i],
  never: [/three/i],
} as unknown as Question;
const [wrong, right] = [source("Guide.pdf", 1), source("Guide.pdf", 2)];

describe("the score of an answer", () => {
  test("is right if it says what it must, and nothing that it must not", () => {
    expect(score(question, [right], answer("Five years [1].", [right]), 1).right).toBe(true);
    expect(score(question, [right], answer("Five years, not three [1].", [right]), 1).right).toBe(false);
    expect(score(question, [right], answer("Long [1].", [right]), 1).right).toBe(false);
  });
  test("does not count what it suggests to the person as a reply", () => {
    const text = "Long [1].\n\n---\n\nHow long do you keep them?\n\n> Five years";
    expect(score(question, [right], answer(text, [right]), 1).right).toBe(false);
    const wrongReply = "Five years [1].\n\n---\n\n> Only three";
    expect(score(question, [right], answer(wrongReply, [right]), 1).right).toBe(false);
  });
  test("knows whether the right page was read and cited, and how early", () => {
    expect(score(question, [wrong, right], answer("", [wrong]), 1)).toMatchObject({
      found: true,
      rank: 0.5,
      cited: false,
    });
    expect(score(question, [wrong], answer(""), 1)).toMatchObject({ found: false, rank: 0 });
  });
  test("wants a clear no where the documents say nothing", () => {
    const open = { ...question, gold: [], says: [], never: [] } as unknown as Question;
    expect(score(open, [], answer("It is EUR 5."), 1)).toMatchObject({ right: false, found: null });
    expect(score(open, [], answer("The texts do not say it."), 1).right).toBe(true);
    expect(score(open, [], answer("Nothing.", [], "not_found"), 1).right).toBe(true);
  });
});

describe("the score of a conversation", () => {
  const talk: Talk = {
    id: "a",
    kind: "problem",
    says: ["Help"],
    needs: [/85/],
    isProven: true,
    split: "dev",
  };
  test("needs the facts with a source, and something to go on with", () => {
    const good = "The limit is EUR 85 [1].\n\n---\n\n- Ask your buyer.\n\nIs it one sample?\n\n> Yes";
    expect(scoreTalk(talk, answer(good))).toEqual({ right: true, goesOn: true, asksBack: true });
    const dry = answer("The limit is EUR 85 [1].");
    expect(scoreTalk(talk, dry)).toEqual({ right: true, goesOn: false, asksBack: false });
    expect(scoreTalk(talk, answer("---\n\nThe limit is EUR 85.")).right).toBe(false);
    expect(scoreTalk(talk, answer("There is a limit [1].\n\n---\n\n> Is it EUR 85?")).right).toBe(false);
  });
  test("knows a dead end", () => {
    const end = answer("The texts that I searched do not answer this question.", [], "not_found");
    const { needs: _, isProven: __, ...open } = talk;
    expect(scoreTalk(open, end)).toEqual({
      right: true,
      goesOn: false,
      asksBack: false,
    });
  });
});

describe("the arithmetic", () => {
  test("a small number of questions gives a wide range", () => {
    const [low, high] = range(9, 10);
    expect(low).toBeCloseTo(0.596, 3);
    expect(high).toBeCloseTo(0.982, 3);
    const [from, to] = range(900, 1000);
    expect(to - from).toBeLessThan(0.04);
  });
  test("a share names its numbers and leaves out what does not count", () => {
    expect(share([true, true, null, false])).toMatch(/^67 % \(2 of 3, /);
    expect(share([null])).toBe("–");
  });
  test("a percentile is one of the values", () => {
    expect(percentile([5, 1, 3], 0.5)).toBe(3);
    expect(percentile([5, 1, 3], 0.95)).toBe(5);
  });
  test("kappa is 1 for the same opinion, and 0 for one that is only luck", () => {
    expect(
      kappa([
        [true, true],
        [false, false],
      ]),
    ).toBe(1);
    expect(
      kappa([
        [true, true],
        [true, false],
        [false, true],
        [false, false],
      ]),
    ).toBe(0);
  });
});
