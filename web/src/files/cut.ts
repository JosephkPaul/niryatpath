/**
 * Cuts the text of a PDF into passages of about 200 words, each with its page, its heading and its place on the page.
 *
 * The same file always gives the same passages, on every device. So an interrupted upload can go on where it stopped.
 */

import { type Box, LIMITS, type Passage } from "./contract.ts";

export interface Line {
  text: string;
  box: Box;
  /** Height of the letters, as a part of the page. */
  size: number;
}

export interface PageText {
  page: number;
  lines: Line[];
  scanned: boolean;
}

const USUAL = 1200;
const SHORT = 400;

/** Names of places in laws and handbooks: "Article 3.18", "ANNEX II", "Rule 11", "Schedule 1". */
const PLACE =
  /^(?:article|chapter|section|sub-?section|annex|appendix|part|title|schedule|rule|regulation|protocol|notification|circular|note)\s+(?:no\.?\s*)?(?:\d+[a-z]?|[ivxlc]+|[a-z])(?:[.-]\w+)*\b[.:)]?/i;
/** These start again from 1 in every annex, so their heading names the annex too. */
const ANNEX = /^(?:annex|schedule|appendix)\b/i;
const INSIDE_ANNEX = /^(?:note|section|sub-?section|part|rule)\b/i;
/** Nothing but the place, and no full stop, which would be the end of a sentence. */
const PLACE_ALONE = new RegExp(`${PLACE.source.replace("[.:)]?", "")}$`, "i");
const NUMBERED = /^(?:\(?(?:\d{1,3}|[a-z]|[ivx]{1,5})[.)]|\d{1,2}(?:\.\d{1,3}){1,3}\.?|[-–•▪*])\s+\S/i;
/** "2.08 Application for IEC", as in Indian handbooks. */
const SECTION = /^\d{1,2}(?:\.\d{1,3}){1,3}\.?\s+\p{Lu}/u;
/** "Article 3.18 ................ 45" in a table of contents. */
const LEADER = /(?:[.…·_]\s?){4,}\s*(?:\|\s*)?(?:\d+|[ivxl]+)\s*$/i;
const SENTENCE_END = /[.;:!?]["”’)]?$/;
/** "QVC = value of the good × 100" is often larger than the text around it, but no heading. */
const FORMULA = /[=×÷±√∑]/;

/**
 * Text without digits, so that "Page 3 of 90" and "Page 4 of 90" count as the same line. But "Article 3.18" and
 * "Article 3.20" are different headings, although both stand at the top of their page.
 */
function pattern(text: string): string {
  const [place = ""] = PLACE.exec(text) ?? [];
  const rest = text.slice(place.length).replace(/\d+/g, "#");
  return (place + rest).toLowerCase().replace(/\s+/g, " ").trim();
}
const isAtEdge = ({ box: [, top, , height] }: Line) => top + height < 0.11 || top > 0.89;
const isPageNumber = (text: string) =>
  /^(?:page\s*)?[-–—\s[(]*(?:\d{1,4}|[ivxl]{1,6})[-–—\s\])]*$/i.test(text);

/** Headers and footers: the same line at the edge of at least four pages. They would be in every passage. */
function repeatedLines(pages: PageText[]): Set<string> {
  const edge = new Map<string, number>();
  const middle = new Map<string, number>();
  for (const { lines } of pages) {
    for (const counts of [edge, middle]) {
      const wanted = lines.filter((line) => isAtEdge(line) === (counts === edge));
      for (const text of new Set(wanted.map((line) => pattern(line.text))))
        counts.set(text, (counts.get(text) ?? 0) + 1);
    }
  }
  return new Set(
    [...edge]
      .filter(([text, count]) => count >= 4 && count > 2 * (middle.get(text) ?? 0))
      .map(([text]) => text),
  );
}

/** The size that most letters have. Larger ones are headings. */
function bodySize(pages: PageText[]): number {
  const letters = new Map<number, number>();
  for (const { text, size } of pages.flatMap(({ lines }) => lines)) {
    const rounded = Math.round(size * 1000) / 1000;
    letters.set(rounded, (letters.get(rounded) ?? 0) + text.length);
  }
  return [...letters].sort((a, b) => b[1] - a[1])[0]?.[0] ?? 0;
}

/** "infor-" and "mation" become one word, but "trade-" and "related" keep their hyphen. The file itself knows which. */
function joiner(pages: PageText[]) {
  const words = new Set(
    pages.flatMap(({ lines }) => lines.flatMap(({ text }) => text.toLowerCase().match(/\p{L}+/gu) ?? [])),
  );
  return (texts: string[]): string =>
    texts.reduce((whole, text) => {
      const [, before] = /(\p{L}+)-$/u.exec(whole) ?? [];
      const [after] = /^\p{Ll}+/u.exec(text) ?? [];
      if (!before || !after) return whole ? `${whole} ${text}` : text;
      return words.has((before + after).toLowerCase()) ? whole.slice(0, -1) + text : whole + text;
    }, "");
}

const union = (boxes: Box[]): Box => {
  const left = Math.min(...boxes.map((box) => box[0]));
  const top = Math.min(...boxes.map((box) => box[1]));
  const right = Math.max(...boxes.map((box) => box[0] + box[2]));
  const bottom = Math.max(...boxes.map((box) => box[1] + box[3]));
  return [left, top, right - left, bottom - top].map((part) => Math.round(part * 1e4) / 1e4) as Box;
};

/** One mark for each column. A line that is higher than the one before starts a new column. */
function marks(lines: Line[]): Box[] {
  const columns: Box[][] = [];
  for (const { box } of lines) {
    const before = columns.at(-1)?.at(-1);
    if (before && box[1] >= before[1] - before[3] / 2) columns.at(-1)?.push(box);
    else columns.push([box]);
  }
  const boxes = columns.map(union);
  return boxes.length <= 4 ? boxes : [union(boxes)];
}

const gapBetween = (above: Line, below: Line) => below.box[1] - (above.box[1] + above.box[3]);

/** Starts a new paragraph: more room above than between lines, another column, or a number at the beginning. */
function isNewParagraph(line: Line, before: Line): boolean {
  const gap = gapBetween(before, line);
  return gap > line.size * 0.9 || gap < -line.size * 2 || NUMBERED.test(line.text);
}

export function cut(all: PageText[]): Passage[] {
  const repeated = repeatedLines(all);
  const usual = bodySize(all.filter(({ scanned }) => !scanned));
  const join = joiner(all);
  const passages: Passage[] = [];
  /** The heading above the current text, and lines that may still belong to it. */
  let heading = "";
  let annex = "";
  let open: Line[] = [];
  /** The last sentence was complete, so the next page does not go on with it. */
  let isOver = true;

  /** `isStart` says that the line does not go on from the line before. */
  function isHeading(
    texts: Line[],
    index: number,
    isStart: boolean,
    scanned: boolean,
    normal: number,
  ): boolean {
    const { text = "", size = 0 } = texts[index] ?? {};
    if (!isStart || text.length > 160 || !/\p{L}/u.test(text)) return false;
    const [place] = PLACE.exec(text) ?? [];
    if (place) {
      // "Article 3 applies to toys" and "Article 3(2) and" are sentences. "Article 3 Scope" and "ARTICLE 3" are headings.
      const rest = text.slice(place.length).trim();
      return rest === "" || (/^(?:[\p{Lu}"“—–-]|\(\p{Lu})/u.test(rest) && !/[.;:,]$/.test(rest));
    }
    if (SECTION.test(text)) return text.length < 100 && !/[.;:,]$/.test(text) && !text.includes(" | ");
    if (scanned || FORMULA.test(text) || size < normal * 1.12 || /[.;,]$|^\(?\w{1,3}\)/.test(text))
      return false;
    // Large letters: at most three lines, with smaller ones below.
    const below = texts.slice(index + 1, index + 4).findIndex((line) => line.size < size * 0.95);
    return below >= 0 || texts.length - index <= 3;
  }

  for (const { page, lines, scanned } of all) {
    const texts = lines.filter(
      (line) => !(isAtEdge(line) && (repeated.has(pattern(line.text)) || isPageNumber(line.text))),
    );
    // A table of contents is full of the right words, but it never has the answer.
    if (texts.filter(({ text }) => LEADER.test(text)).length > texts.length * 0.4) continue;

    const normal = Math.max(usual, bodySize([{ page, lines: texts, scanned }]));
    let current: Line[] = [];
    const length = () => current.reduce((sum, { text }) => sum + text.length + 1, 0);
    const flush = () => {
      const text = join(current.map((line) => line.text)).slice(0, LIMITS.passageLength);
      if (text.trim()) passages.push({ page, heading, text, boxes: marks(current), scanned });
      current = [];
    };

    for (const [index, line] of texts.entries()) {
      const before = texts[index - 1];
      const after = texts[index + 1];
      const isStart = before
        ? open.length > 0 || isNewParagraph(line, before)
        : isOver || PLACE_ALONE.test(line.text); // whatever the last page ended with, such as a table
      if (isHeading(texts, index, isStart, scanned, normal)) {
        flush();
        // Two headings below each other belong together, such as "Article 3.18" and "Statement on origin".
        const isNext =
          open.length > 0 && heading.length < 160 && !PLACE.test(line.text) && !SECTION.test(line.text);
        open = isNext ? [...open, line] : [line];
        const [place] = PLACE.exec(open[0]?.text ?? "") ?? [];
        if (place && !INSIDE_ANNEX.test(place)) annex = ANNEX.test(place) ? place : "";
        const parts = [place && annex !== place ? annex : "", join(open.map(({ text }) => text))];
        heading = parts.filter(Boolean).join(", ").slice(0, 200);
        continue;
      }
      // The title of an article often has normal letters: a short line directly below the number, without a full stop.
      const number = open[0];
      const isTitle =
        open.length === 1 &&
        PLACE.exec(number?.text ?? "")?.[0].length === number?.text.length &&
        line.text.length < 100 &&
        !SENTENCE_END.test(line.text) &&
        !NUMBERED.test(line.text) &&
        // The title stands closer to its number than to the text below it.
        (!after ||
          isNewParagraph(after, line) ||
          (number !== undefined && gapBetween(line, after) > gapBetween(number, line) + line.size * 0.4));
      if (isTitle) {
        open = [...open, line];
        heading = `${heading} ${line.text}`.slice(0, 200);
        continue;
      }
      open = [];
      const size = length();
      const isBreak = !before || isNewParagraph(line, before);
      const isFull =
        size + line.text.length > LIMITS.passageLength ||
        (size >= SHORT && isBreak && size + paragraphLength(texts, index) > USUAL) ||
        (size >= USUAL && SENTENCE_END.test(before?.text ?? ""));
      if (isFull) flush();
      current.push(
        line.text.length > LIMITS.passageLength ? { ...line, text: line.text.slice(0, USUAL) } : line,
      );
    }
    flush();
    isOver = open.length > 0 || SENTENCE_END.test(texts.at(-1)?.text ?? ".");
  }
  return passages;
}

/** How long the paragraph is that begins at this line. */
function paragraphLength(lines: Line[], start: number): number {
  let sum = 0;
  for (let index = start; index < lines.length; index += 1) {
    const [line, before] = [lines[index], lines[index - 1]];
    if (!line || (index > start && before && isNewParagraph(line, before))) break;
    sum += line.text.length + 1;
  }
  return sum;
}
