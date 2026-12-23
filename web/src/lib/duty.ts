/** What the pages say about the duty of a product group with one or more tariff lines. */

import type { Schema } from "~/api/client";

type Line = Schema["LineInfo"];

export interface Range {
  min: number;
  max: number;
}

export function hasGsp(line: Line): boolean {
  return line.gsp_status === "reduced" || line.gsp_status === "duty_free";
}

/** The rate an importer pays today. null when the duty is charged by weight or has other parts. */
export function rateToday(line: Line): number | null {
  return hasGsp(line) ? line.gsp_pct : line.mfn_pct;
}

export function rangeOf(rates: (number | null)[]): Range | null {
  const known = rates.filter((rate) => rate !== null);
  return known.length > 0 ? { min: Math.min(...known), max: Math.max(...known) } : null;
}

/** The tariff repeats all parent texts. What all lines have in common does not help to tell them apart. */
export function lineNames(lines: Line[]): string[] {
  const levels = lines.map((line) => line.description.split(" > "));
  const [first = []] = levels;
  const differs = first.findIndex((level, index) => levels.some((other) => other[index] !== level));
  // Without a difference, for example with a single line, the last two levels say enough.
  return levels.map((parts) => parts.slice(differs < 0 ? -2 : differs).join(" › "));
}

/** The line that the user means, or any line if all of them pay the same. undefined: the user has to choose. */
export function lineOf(lines: Line[], code: string): Line | undefined {
  const duties = new Set(lines.map((line) => `${line.base_rate}|${line.gsp_pct}|${line.staging.code}`));
  const chosen = lines.find((line) => code.length >= 8 && line.code === code.slice(0, 8));
  return chosen ?? (duties.size === 1 ? lines[0] : undefined);
}

/** "189.6 EUR/100 kg" cannot be calculated without a weight. */
export function goesByWeight(line: Line): boolean {
  return /EUR.*kg/.test(line.base_rate);
}

/** "9 + EA" and "189.6 EUR/100 kg" have a part that is no percentage, so the rate alone would be too low. */
export function hasOtherCharges(line: Line): boolean {
  return /[a-z]/i.test(line.base_rate);
}

export interface Period {
  label: string;
  from: string;
  rate: number | null;
  text: string;
  duty: number;
  saving: number;
}

/** Joins years with the same duty: 2027, 2028, 2029, "2030 →". */
export function periods(years: Schema["YearRow"][]): Period[] {
  const groups: Schema["YearRow"][][] = [];
  for (const year of years) {
    const group = groups.at(-1);
    if (group?.[0]?.duty_payable === year.duty_payable && group[0].duty_text === year.duty_text)
      group.push(year);
    else groups.push([year]);
  }
  return groups.flatMap((group, index) => {
    const [first, last] = [group[0], group.at(-1)];
    if (!first || !last) return [];
    const [from, to] = [first.starts.slice(0, 4), last.ends.slice(0, 4)];
    const isOpen = index === groups.length - 1;
    return {
      label: isOpen ? `${from} →` : from === to ? from : `${from}–${to}`,
      from,
      rate: first.duty_pct,
      text: first.duty_text,
      duty: first.duty_payable,
      saving: first.saving,
    };
  });
}
