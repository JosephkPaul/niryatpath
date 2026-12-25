/**
 * Reads the numbers of a text as people mean them, so that an answer can be compared with a law: "1,00,000" and "one lakh",
 * "three years" and "3 years", "30.06.2027" and "30 June 2027".
 */

export interface Fact {
  /** The same number in all ways to read it: "1.000" can be a thousand or one. */
  values: string[];
  /** What it measures, such as "year", "%" or "€". "date" for a whole date, "place" for "Article 5", "" if nothing is said. */
  unit: string;
  /** One digit or a word, such as "these two rules". */
  isSmall: boolean;
}

const names = (text: string) => text.split(" ");
const WORDS = new Map<string, number>([
  ...names(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen",
  ).map((word, value) => [word, value] as const),
  ...names("twenty thirty forty fifty sixty seventy eighty ninety").map(
    (word, index) => [word, 20 + 10 * index] as const,
  ),
]);
const MONTHS = names("jan feb mar apr may jun jul aug sep oct nov dec");
/** The first word of a line is the name of the unit. */
const UNITS = new Map(
  [
    "% percent per",
    "€ eur euro euros",
    "$ usd dollar dollars",
    "₹ inr rs rupee rupees",
    "lakh lakhs",
    "crore crores",
    "kg kgs kilogram kilograms",
    "t mt ton tons tonne tonnes metric",
    "mg/kg",
    "µg/kg μg/kg",
    "hour hours",
    "working business",
    "day days calendar",
    "week weeks",
    "month months",
    "year years",
    "v volt volts",
  ].flatMap((line) => {
    const [unit = "", ...others] = names(line);
    return [unit, ...others].map((name) => [name, unit] as const);
  }),
);

/** In small letters: "1 000", "1,00,000", "0,5", "30.06.2027", "three". */
const NUMBER = new RegExp(
  `\\d+(?:[.,]\\d+| (?=\\d{3}(?!\\d))\\d{3})*|\\b(?:${[...WORDS.keys()].join("|")})\\b`,
  "g",
);
/** The word behind a number, and the year behind a month. */
/** Between them may be the raised number of a footnote. */
const BEHIND = /^(?:st|nd|rd|th)?[⁰¹²³⁴-⁹]*[ -]?([%€$₹]|[a-zµμ]+(?:\/kg)?)(?:\.?,? (\d{4}))?/;
/** A currency in front of a number, or the name of a place in a law. */
const IN_FRONT =
  /(?:(€|\$|₹|\beur|\busd|\binr|\brs)\.?|\b(?:art(?:icles?|\.)|para\w*|annex(?:es)?|appendix|chapters?|sections?|headings?|notes?|rules?|points?|box|tables?|pages?|no\.?|year) \(?(?:[\d.]+(?:,| and| or| to) )*) ?$/;
/** "0901 21 00" and "0901.21.00" are one code, and "31/10/2017" is a date. */
const CODE = /\b(\d{4})[ .](\d{2})[ .](\d{2})(?:[ .](\d{2}))?\b/g;
const SLASHED_DATE = /\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b/g;
const HINDI_ZERO = 0x0966;

const tidy = (text: string) =>
  text
    .replace(/[०-९]/g, (digit) => String(digit.charCodeAt(0) - HINDI_ZERO))
    .replace(CODE, "$1$2$3$4")
    .replace(SLASHED_DATE, "$1.$2.$3");

/** Without zeros that change nothing: "03.50" is "3.5". */
const short = (number: string) =>
  number
    .replace(/^0+(?=\d)/, "")
    .replace(/(\.\d*?)0+$/, "$1")
    .replace(/\.$/, "");

function readings(number: string): string[] {
  const whole = number.replaceAll(" ", "");
  if (/^\d+$/.test(whole)) return [short(whole)];
  // "1.000" and "1,000": a thousand for some and one for others.
  if (/^[1-9]\d{0,2}[.,]\d{3}$/.test(whole)) {
    return [whole.replace(/\D/, ""), short(whole.replace(",", "."))];
  }
  if (/^[1-9]\d{0,2}(?:,\d{2,3})*,\d{3}(?:\.\d+)?$/.test(whole)) return [short(whole.replaceAll(",", ""))];
  if (/^[1-9]\d{0,2}(?:\.\d{3}){2,}$/.test(whole)) return [whole.replaceAll(".", "")];
  return [short(whole.replace(",", "."))];
}

const date = (year: string, month: number, day: string): Fact => ({
  values: [`${year}-${month}-${Number(day)}`],
  unit: "date",
  isSmall: false,
});

export function factsIn(original: string): Fact[] {
  const text = tidy(original).toLowerCase();
  const facts: Fact[] = [];
  let tens = 0; // "twenty" of "twenty-four"
  let dateEnd = 0; // the year of a date is no number of its own
  for (const { 0: number, index } of text.matchAll(NUMBER)) {
    if (index < dateEnd) continue;
    const end = index + number.length;
    const [behind = "", next = "", year] = BEHIND.exec(text.slice(end, end + 24)) ?? [];
    const word = WORDS.get(number);
    if (word !== undefined && word >= 20 && WORDS.has(next)) {
      tens = word;
      continue;
    }
    const month = year ? MONTHS.indexOf(next.slice(0, 3)) + 1 : 0;
    const [day = "", middle = "", last = ""] = number.split(".");
    if (year && month > 0) {
      facts.push(date(year, month, number));
      dateEnd = end + behind.length;
    } else if (last.length === 4) {
      facts.push(date(last, Number(middle), day));
    } else {
      const values = word === undefined ? readings(number) : [String(word + tens)];
      const [place, currency = ""] = IN_FRONT.exec(text.slice(Math.max(0, index - 30), index)) ?? [];
      const isInList =
        /^[.)]\s/.test(text.slice(end, end + 2)) && /(?:^|[\s(])$/.test(text.slice(0, index).slice(-1));
      const unit = UNITS.get(currency) ?? UNITS.get(next) ?? (place || isInList ? "place" : "");
      const times = { lakh: 1e5, crore: 1e7 }[UNITS.get(next) ?? ""];
      facts.push(
        times
          ? {
              values: values.map((value) => String(Math.round(Number(value) * times))),
              unit: "₹",
              isSmall: false,
            }
          : { values, unit, isSmall: number.length === 1 || word !== undefined },
      );
    }
    tens = 0;
  }
  return facts;
}

/** Every number of a text without its unit. Whoever reads the code 0901 21 00 may also speak of the heading 0901. */
export function bareNumbers(text: string): Set<string> {
  const plain = tidy(text);
  const numbers = plain.match(/\d+(?:[.,]\d+| (?=\d{3}(?!\d))\d{3})*/g) ?? [];
  const codes = numbers.filter((number) => /^\d{8}(?:\d{2})?$/.test(number));
  const headings = codes.flatMap((code) => [code.slice(0, 8), code.slice(0, 6), code.slice(0, 4)]);
  return new Set([...numbers, ...headings].flatMap(readings));
}
