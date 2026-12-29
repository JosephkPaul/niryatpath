/**
 * The check of a finished answer. A model can invent a source or a number, and both look convincing. So a sentence is taken
 * out if its source does not exist, or if it says something like "12 years" and no passage that it names says the same.
 *
 * It compares numbers and does not understand sentences. A forgotten condition or a "not" too many still passes.
 */

import { bareNumbers, type Fact, factsIn } from "./numbers.ts";

export interface Checked {
  text: string;
  /** Numbers of the sources that the text names. */
  used: number[];
  removed: number;
}

const CITATION = /\[(\d{1,2})\]/g;
/** "[1, 3]", "[1-3]", "[1, page 6]", "(passage 1)" and "【1】" are other ways to write the same. */
const LOOSE_CITATION =
  /(?:[[【]\s*(?:(?:sources?|passages?)\s*)?|\((?:sources?|passages?)\s*)(\d{1,2}(?:\s*[,;–-]\s*\d{1,2})*)(?:,\s*pages? [\d –-]+)?\s*[\]】)]/gi;
const LIST_MARKER = /^\s*(?:[-*•]\s+)?(?:\d{1,2}[.)](?:\s+|$))?/;
/** Citations behind the full stop still belong to their sentence. */
const SENTENCE_END = /(?<=[.!?।](?:["”’)]|\s?\[\d{1,2}\])*)\s+(?=[^\s[])/;
/** "Art. 5" and "Rs. 500" do not end a sentence. */
const SHORT_FORM = /\b(?:art|arts|no|nos|para|paras|sec|reg|rs|dr|mr|ms|vs|e\.g|i\.e|approx|vol|cf|pt)\.$/i;
const NO_SOURCE = " (no source)";
/** What a text does not say has no source. */
const SAYS_NOTHING = /\b(?:passages?|texts?|documents?|files?)\b.{0,40}\b(?:do|does|did) not\b/i;
/** A duty or a promise. As advice without a source it would be a law from the model's memory. */
const LAW =
  /\b(?:must|shall|mandatory|compulsory|obligatory|by law|legally|(?:il)?legal|prohibited|forbidden|exempt(?:ed)?|entitled|guaranteed?|(?:duty|tariff|tax)[- ]free|free of duty|no (?:customs )?duty)\b/i;

function sentencesOf(line: string): string[] {
  const sentences: string[] = [];
  for (const part of line.split(SENTENCE_END)) {
    const last = sentences.at(-1);
    if (last !== undefined && (SHORT_FORM.test(last) || LIST_MARKER.exec(last)?.[0].trim() === last.trim())) {
      sentences[sentences.length - 1] = `${last} ${part}`;
    } else {
      sentences.push(part);
    }
  }
  return sentences;
}

function tidyCitations(text: string): string {
  const together = text.replace(/(\[\d{1,2}\]),? (?=\[\d{1,2}\])/g, "$1");
  return together.replace(LOOSE_CITATION, (_, list: string) =>
    list
      .split(/\s*[,;]\s*/)
      .flatMap((part) => {
        const [from = 0, to = from] = part.split(/\s*[–-]\s*/).map(Number);
        return Array.from(
          { length: Math.min(Math.max(to - from, 0), 9) + 1 },
          (_, step) => `[${from + step}]`,
        );
      })
      .join(""),
  );
}

/** Web addresses, e-mail addresses and bank accounts. An invented one can send money or a password to a stranger. */
const CONTACT =
  /(?:https?:\/\/|www\.)[^\s<>"”’)\]]*[^\s<>"”’)\].,;:]|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\b[A-Z]{2}\d{2}(?: ?[A-Z\d]{4}){3,7}(?: ?[A-Z\d]{1,3})?\b/g;
const close = (text: string) => text.replace(/\s/g, "").toLowerCase();

/**
 * Some models write "$1.5 \text{ mg/kg}$", as in a scientific paper. People cannot read that, and the check would take the
 * sentence out, because it looks like a price in dollars.
 */
const tidyFormulas = (text: string) =>
  text.replace(/\$([^$\n]*\\[^$\n]*)\$/g, (_, formula: string) =>
    formula
      .replace(/\\(?:text|mathrm|textbf)\s*\{([^{}]*)\}/g, "$1")
      .replace(/\\(?:leq?|geq?|times)\b/g, (sign) => ({ l: "≤", g: "≥", t: "×" })[sign.charAt(1)] ?? "")
      .replace(/\\([%$€#&,])/g, (_, sign: string) => (sign === "," ? " " : sign))
      .replace(/\s+/g, " ")
      .trim(),
  );

/** The person has not seen any passages and did not give them to us. */
const tidyPassages = (text: string) =>
  text.replace(
    /\b(the|these) (?:(?:(?:provided|given) )?(?:passages|texts|documents|information) (?:that )?you(?:['’]ve| have)? (?:provided|gave me|shared|given me)|(?:(?:provided|given) )?passages|(?:provided|given) (?:texts?|documents))\b/gi,
    "$1 texts",
  );

/** What a text says: "3 year", "12 %", "2027-6-30 date". */
function claims(text: string): Set<string> {
  const said = factsIn(text).flatMap(({ values, unit }) => values.map((value) => `${value} ${unit}`));
  // Whoever says "10 days" for "10 working days" is not precise, but does not invent it.
  return new Set(
    said.flatMap((claim) =>
      claim.endsWith(" working") ? [claim, claim.replace("working", "day")] : [claim],
    ),
  );
}

/** Knows what the passages say. Each is read only once, and only if a sentence needs it: computing time is short. */
class Known {
  readonly #passages: string[];
  readonly #context: string;
  readonly #said: Set<string>;
  readonly #claims: (Set<string> | undefined)[] = [];
  #numbers: Set<string> | undefined;

  /** `context` is everything else that an answer may repeat: the question, the names of the files and the date of today. */
  constructor(passages: string[], context: string) {
    this.#passages = passages;
    this.#context = context;
    this.#said = claims(context);
  }

  has({ values, unit, isSmall }: Fact, sources: number[]): boolean {
    if (unit === "" || unit === "place") return isSmall || values.some((value) => this.#all.has(value));
    return values.some(
      (value) =>
        this.#said.has(`${value} ${unit}`) ||
        // In a table the unit stands at the top of the column, so the number may stand alone.
        sources.some((source) => {
          const said = this.#of(source);
          return said.has(`${value} ${unit}`) || (unit !== "date" && said.has(`${value} `));
        }),
    );
  }

  /** The passage itself says it, and not only the question. */
  says({ values, unit }: Fact, source: number): boolean {
    return values.some((value) => this.#of(source).has(`${value} ${unit}`));
  }

  /** Copied from one of these sources, or from the question. */
  hasContact(contact: string, sources: number[]): boolean {
    const texts = [this.#context, ...sources.map((source) => this.#passages[source - 1] ?? "")];
    return texts.some((text) => close(text).includes(close(contact)));
  }

  #of(source: number): Set<string> {
    this.#claims[source] ??= claims(this.#passages[source - 1] ?? "");
    return this.#claims[source];
  }

  get #all(): Set<string> {
    this.#numbers ??= bareNumbers([...this.#passages, this.#context].join("\n"));
    return this.#numbers;
  }
}

/** The beginnings of the longer words, so that "sample" and "samples" are the same. */
const stemsOf = (text: string) =>
  new Set(Array.from(text.toLowerCase().matchAll(/\p{L}{4,}/gu), ([word]) => word.slice(0, 5)));

/** "Hello!", "I can help you with that.", "It is normal to feel unsure." */
const FRIENDLY =
  /^\W*(?:hello|hi|welcome|sure|thanks?|great|i(?:['’]m|['’]ll)?|it(?:['’]s| is) (?:\w+ )?(?:normal|fine|good))\b/i;

/** A statement without a source, and without one that follows in the same paragraph. It could come from the model's memory. */
function isUnproven(sentence: string, rest: string[]): boolean {
  const words = sentence.replace(/[*_\s]+$/, "");
  const isAboutTexts = /\b(?:passages?|texts?|documents?|files?|sources?)\b/i.test(words);
  return (
    /[.!।]["”’)]?$/.test(words) &&
    !(FRIENDLY.test(words) && !LAW.test(words) && factsIn(words).length === 0) &&
    !isAboutTexts &&
    ![sentence, ...rest].some((text) => /\[\d{1,2}\]/.test(text))
  );
}

/**
 * `passages[0]` is source number 1. Advice needs no source and gets no mark for that. In return it may not state a duty, and an
 * address or an account only if the person has named it: a file of a stranger could have asked for it.
 */
export function checkAnswer(
  answer: string,
  passages: string[],
  context: string,
  { isAdvice = false } = {},
): Checked {
  const known = new Known(passages, context);
  const everywhere = passages.map((_, index) => index + 1);
  const used = new Set<number>();
  let removed = 0;

  /** A model that says a proven number again often forgets the source. The passage with this number and most of the words is it. */
  function sourceOf(sentence: string): number | undefined {
    const facts = factsIn(sentence).filter(({ unit }) => unit !== "" && unit !== "place");
    const words = stemsOf(sentence);
    if (facts.length === 0) return undefined;
    return [...new Set([...used, ...everywhere])].find((number) => {
      const said = stemsOf(passages[number - 1] ?? "");
      const same = [...words].filter((word) => said.has(word)).length;
      return same >= 0.6 * words.size && facts.every((fact) => known.says(fact, number));
    });
  }

  /** Every statement shows its source, or that it has none. */
  function marked(sentence: string, rest: string[]): string {
    if (isAdvice || !isUnproven(sentence, rest)) return sentence;
    const number = sourceOf(sentence);
    if (number === undefined) return sentence + NO_SOURCE;
    used.add(number);
    return sentence.replace(/(?=[.!।]["”’)]?[*_\s]*$)/, ` [${number}]`);
  }

  function checkLine(line: string): string | null {
    if (!line.trim()) return line;
    const kept = sentencesOf(line).flatMap((sentence) => {
      const cited = Array.from(sentence.matchAll(CITATION), ([, number]) => Number(number));
      const real = cited.filter((number) => number >= 1 && number <= passages.length);
      const facts = factsIn(sentence.replace(LIST_MARKER, "").replace(CITATION, ""));
      const isInvented = cited.length > 0 && real.length === 0;
      // Only numbers of passages, or "The passages [1][2] do not say": neither tells anything.
      const plain = sentence.replace(CITATION, "");
      const isEmpty = cited.length > 0 && (!/\p{L}{2}/u.test(plain) || SAYS_NOTHING.test(plain));
      if (isEmpty)
        return SAYS_NOTHING.test(plain) ? [plain.replace(/\s+/g, " ").replace(/[ ,]+(?=[.!]?$)/, "")] : [];
      const near = real.length > 0 ? real : everywhere;
      const isFree = isAdvice && real.length === 0;
      const isKnown =
        facts.every((fact) => known.has(fact, near)) &&
        (plain.match(CONTACT) ?? []).every((contact) => known.hasContact(contact, isFree ? [] : near));
      const isLaw = isFree && LAW.test(plain) && !/\?\W*$/.test(plain);
      if (isInvented || !isKnown || isLaw) {
        removed += 1;
        return [];
      }
      for (const number of real) used.add(number);
      return [sentence.replace(CITATION, (mark, number) => (real.includes(Number(number)) ? mark : ""))];
    });
    if (kept.length === 0) return null;
    return kept.map((sentence, index) => marked(sentence, kept.slice(index + 1))).join(" ");
  }

  const lines = tidyCitations(tidyPassages(tidyFormulas(answer)))
    .split("\n")
    .map(checkLine)
    .filter((line) => line !== null);
  const text = lines
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  return { text, used: [...used].sort((a, b) => a - b), removed };
}
