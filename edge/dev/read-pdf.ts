/**
 * Reads PDFs in the same way as the browser, without the scans, and shows the passages.
 *
 *   node dev/read-pdf.ts file.pdf [page]
 */

import { readFile } from "node:fs/promises";
import { basename } from "node:path";
import { fileURLToPath } from "node:url";
import { cut, type PageText } from "../../web/src/files/cut.ts";
import { linesOf, needsScan, type Piece } from "../../web/src/files/lines.ts";

const PDFJS = new URL("../../web/node_modules/pdfjs-dist/", import.meta.url);

export async function readPdf(path: string) {
  const pdfjs = await import(new URL("legacy/build/pdf.mjs", PDFJS).href);
  const folder = (name: string) => `${fileURLToPath(new URL(name, PDFJS).href).replaceAll("\\", "/")}/`;
  const pdf = await pdfjs.getDocument({
    data: new Uint8Array(await readFile(path)),
    cMapUrl: folder("cmaps"),
    standardFontDataUrl: folder("standard_fonts"),
    wasmUrl: folder("wasm"),
    verbosity: 0,
  }).promise;
  const pages: PageText[] = [];
  let scans = 0;
  for (let number = 1; number <= pdf.numPages; number += 1) {
    const page = await pdf.getPage(number);
    const { width, height, transform } = page.getViewport({ scale: 1 });
    const { items } = await page.getTextContent();
    const lines = linesOf(items.filter((item: object) => "str" in item) as Piece[], {
      width,
      height,
      transform,
    });
    if (needsScan(lines)) scans += 1;
    pages.push({ page: number, lines: needsScan(lines) ? [] : lines, scanned: false });
    page.cleanup();
  }
  await pdf.loadingTask.destroy();
  return { pages, passages: cut(pages), scans };
}

if (import.meta.main) {
  const [path = "", only] = process.argv.slice(2);
  const start = performance.now();
  const { pages, passages, scans } = await readPdf(path);
  const seconds = ((performance.now() - start) / 1000).toFixed(1);
  for (const { page, heading, text, boxes } of passages.filter((passage) => String(passage.page) === only)) {
    console.log(`\n--- page ${page} [${heading}] ${text.length} ${JSON.stringify(boxes)}\n${text}`);
  }
  const lengths = passages.map(({ text }) => text.length).sort((a, b) => a - b);
  const at = (part: number) => lengths[Math.floor((lengths.length - 1) * part)];
  const facts = `${pages.length} pages, ${scans} without text, ${passages.length} passages`;
  console.log(`${basename(path)}: ${facts}, length ${at(0.1)}/${at(0.5)}/${at(0.9)}, ${seconds} s`);
}
