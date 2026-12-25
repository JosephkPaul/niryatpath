/** Puts the pieces of text that pdf.js finds on a page together to lines. */

import type { Line } from "./cut.ts";

/** What we use of the pieces of pdf.js. */
export interface Piece {
  str: string;
  /** Position and size of the letters in the coordinates of the PDF, which start at the bottom left. */
  transform: number[];
  width: number;
}

export interface Page {
  width: number;
  height: number;
  /** From the coordinates of the PDF to those of the screen, also for turned pages. */
  transform: number[];
}

/** Private characters and signs for "unknown". Many of them mean that the font of the PDF hides its letters. */
const UNREADABLE = /\p{Co}|\p{Cc}|\uFFFD/gu;

const CELL = " | ";
const RAISED = "⁰¹²³⁴⁵⁶⁷⁸⁹";
/** "1." or "(a)" in front of a paragraph. */
const LIST_NUMBER = /^\s*\(?(?:\d{1,3}|[a-z]|[ivx]{1,5})[.)]\s*$/i;

/** Lines that fill the whole width have large gaps too, but all of them are equal and stand between single words. */
function isJustified(text: string, gaps: number[], height: number): boolean {
  if (gaps.length < 2 || Math.max(...gaps) - Math.min(...gaps) > height * 0.2) return false;
  return text
    .split(CELL)
    .slice(1, -1)
    .every((part) => /^\p{L}[\p{L}'’,;/-]*$/u.test(part.trim()));
}

function place({ transform: [a = 0, b = 0, c = 0, d = 0, e = 0, f = 0] }: Page, piece: Piece) {
  const [pa = 0, pb = 0, pc = 0, pd = 0, x = 0, y = 0] = piece.transform;
  const height = Math.hypot(a * pc + c * pd, b * pc + d * pd);
  const isUpright = Math.abs(b * pa + d * pb) < Math.abs(a * pa + c * pb) * 0.2;
  return { left: a * x + c * y + e, base: b * x + d * y + f, height, isUpright };
}

export function linesOf(pieces: Piece[], page: Page): Line[] {
  interface Open {
    text: string;
    left: number;
    right: number;
    base: number;
    height: number;
    /** The wide gaps in the line. */
    gaps: number[];
  }
  const lines: Open[] = [];
  let hasSpace = false;
  for (const piece of pieces) {
    if (piece.str.trim() === "") {
      hasSpace ||= piece.str !== "";
      continue;
    }
    const { left, base, height, isUpright } = place(page, piece);
    if (!isUpright) continue; // stamps and notes at the side of the page
    const right = left + piece.width;
    const last = lines.at(-1);
    const gap = last ? left - last.right : 0;
    // The same line, also for small raised numbers. It only goes to the right.
    if (last && Math.abs(base - last.base) < Math.max(last.height, height) * 0.55 && gap > -height) {
      // Cells of a table stay apart, so that nobody reads "5 12" as one number.
      const isCell = gap > last.height * 1.8 && !LIST_NUMBER.test(last.text);
      if (isCell) last.gaps.push(gap);
      const isRaised = height < last.height * 0.9 && base < last.base - last.height * 0.2;
      const words = isRaised
        ? piece.str.replace(/\d/g, (digit) => RAISED[Number(digit)] ?? digit)
        : piece.str;
      last.text += (isCell ? CELL : hasSpace || gap > last.height * 0.18 ? " " : "") + words;
      last.right = Math.max(last.right, right);
      last.height = Math.max(last.height, height);
    } else {
      lines.push({ text: piece.str, left, right, base, height, gaps: [] });
    }
    hasSpace = false;
  }
  return lines.flatMap(({ text, left, right, base, height, gaps }) => {
    const clean = (isJustified(text, gaps, height) ? text.replaceAll(CELL, " ") : text)
      .replace(/\u00AD/g, "")
      .replace(/\s+/g, " ")
      .trim();
    if (!clean) return [];
    const [x, y] = [left / page.width, (base - height) / page.height];
    // Letters like "g" reach below their line.
    const box: Line["box"] = [x, y, (right - left) / page.width, (height * 1.25) / page.height];
    return [{ text: clean, box, size: height / page.height }];
  });
}

/** A page without readable letters is a picture of a page, and has to be read as one. */
export function needsScan(lines: Line[]): boolean {
  const text = lines.map((line) => line.text).join("");
  const unreadable = text.match(UNREADABLE)?.length ?? 0;
  return text.length < 40 || unreadable > text.length * 0.2;
}
