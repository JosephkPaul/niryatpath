/**
 * The check of a finished answer. A model can invent a source or a number, and both look convincing. So every sentence
 * with a source that does not exist, or with a number that stands in no passage, is taken out.
 */

export interface Checked {
  text: string;
  /** Numbers of the sources that the text names. */
  used: number[];
  removed: number;
}

const CITATION = /\[(\d{1,2})\]/g;
/** "[1, 3]", "[1-3]" and "【1】" are other ways to write the same. */
const LOOSE_CITATION = /[[【](?:source\s*)?(\d{1,2}(?:\s*[,;–-]\s*\d{1,2})*)[\]】]/gi;
const NUMBER = /\d+(?:[.,]\d+)*/g;
const LIST_MARKER = /^\s*(?:[-*•]\s+)?(?:\d{1,2}[.)]\s+)?/;
/** A small number matters only when it measures something. "These 2 rules" is no fact from a file. */
const UNIT =
  /^\s?(?:%|per\s?cent|euros?\b|eur\b|kg\b|tonnes?\b|(?:working |calendar )?(?:days?|weeks?|months?|years?)\b|lakh|crore)/i;
const CURRENCY = /(?:€|\$|₹|\beur|\busd|\binr|\brs\.?)\s?$/i;

const SMALL =
  "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen";
const WORDS = new Map<string, number>([
  ...`${SMALL} seventeen eighteen nineteen`.split(" ").map((word, value) => [word, value] as const),
  ...["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"].map(
    (word, index) => [word, 20 + index * 10] as const,
  ),
  ["hundred", 100],
  ["thousand", 1000],
]);
const NUMBER_WORD = new RegExp(`\\b(?:${[...WORDS.keys()].join("|")})\\b`, "gi");

/** "1,000.50" and "1000.5" are the same number. A dot between groups of three can also separate thousands. */
function readings(number: string): string[] {
  const plain = (text: string) =>
    text
      .replace(/^0+(?=\d)/, "")
      .replace(/(\.\d*?)0+$/, "$1")
      .replace(/\.$/, "");
  const english = plain(number.replaceAll(",", ""));
  return /^\d{1,3}(?:\.\d{3})+$/.test(number) ? [english, plain(number.replaceAll(".", ""))] : [english];
}

function numbersIn(text: string): Set<string> {
  const found = new Set((text.match(NUMBER) ?? []).flatMap(readings));
  // The laws write "within twelve months", and the answer may say "12 months".
  for (const word of text.match(NUMBER_WORD) ?? []) found.add(String(WORDS.get(word.toLowerCase())));
  return found;
}

function hasUnknownNumber(sentence: string, known: Set<string>): boolean {
  const words = sentence.replace(LIST_MARKER, "").replace(CITATION, "");
  for (const { 0: number, index } of words.matchAll(NUMBER)) {
    const isMeasured = UNIT.test(words.slice(index + number.length)) || CURRENCY.test(words.slice(0, index));
    if (/^\d$/.test(number) && !isMeasured) continue;
    if (!readings(number).some((reading) => known.has(reading))) return true;
  }
  return false;
}

/** Citations behind the full stop still belong to their sentence. */
const SENTENCE_END = /(?<=[.!?](?:["”’)]|\s?\[\d{1,2}\])*)\s+(?=[^\s[])/;
/** "Art. 5" and "No. 3" do not end a sentence. */
const SHORT_FORM = /\b(?:art|arts|no|nos|para|paras|sec|reg|dr|mr|ms|vs|e\.g|i\.e|approx|vol|cf|pt)\.$/i;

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
  return text.replace(LOOSE_CITATION, (_, list: string) =>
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

/** `passages[0]` is source number 1. The question counts too, because people name amounts in it. */
export function checkAnswer(answer: string, passages: string[], question: string): Checked {
  const known = numbersIn([...passages, question].join("\n"));
  const used = new Set<number>();
  let removed = 0;
  const lines = tidyCitations(answer)
    .split("\n")
    .map((line) => {
      if (!line.trim()) return line;
      const kept = sentencesOf(line).flatMap((sentence) => {
        const cited = [...sentence.matchAll(CITATION)].map(([, number]) => Number(number));
        const real = cited.filter((number) => number >= 1 && number <= passages.length);
        if ((cited.length > 0 && real.length === 0) || hasUnknownNumber(sentence, known)) {
          removed += 1;
          return [];
        }
        for (const number of real) used.add(number);
        return [sentence.replace(CITATION, (mark, number) => (real.includes(Number(number)) ? mark : ""))];
      });
      return kept.length > 0 ? kept.join(" ") : null;
    })
    .filter((line) => line !== null);
  const text = lines
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  return { text, used: [...used].sort((a, b) => a - b), removed };
}
