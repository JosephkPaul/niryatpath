/** The measuring tool needs tests as well. A mistake here would make a bad change look good. */

import { describe, expect, test } from "vitest";
import type { FileAnswer, FileSource } from "../../web/src/files/contract.ts";
import type { Question } from "../evals/questions.ts";
import { kappa, percentile, range, score, share } from "../evals/score.ts";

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
