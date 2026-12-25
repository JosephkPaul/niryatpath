/** Reads a PDF in the browser. The parts for it are large, so they are loaded only when somebody needs them. */

import type { PDFDocumentProxy, PDFPageProxy, RenderTask } from "pdfjs-dist";
import type { Worker as Recognizer } from "tesseract.js";
import type { PageText } from "./cut";
import { linesOf, needsScan, type Piece } from "./lines";
import { texts } from "./texts";

/** Copied there by the plugin in vite.config.ts. The page may not load programs from other websites. */
const PARTS = "/pdf/";
/** Pixels for each point of a scanned page. Text recognition works best with letters of about 30 pixels. */
const SCAN_ZOOM = 2.6;
const SCAN_PIXELS = 3200;

export class UnreadablePdf extends Error {}

/** A PDF in the storage. Its address is valid for some minutes only, so a new one may be needed. */
export interface Stored {
  bytes: number;
  address: () => Promise<string>;
  /** Called when a part cannot be loaded. The page that needs it would wait for ever. */
  onLost: (problem: Error) => void;
}

/**
 * Loads only the parts that a page needs. PDF.js could do that alone, but only if the storage told the browser that it knows
 * parts, and it does not. Then PDF.js loads everything, and the traffic of the month is gone after some dozens of openings.
 */
function partsOf({ PDFDataRangeTransport }: typeof import("pdfjs-dist"), { bytes, address, onLost }: Stored) {
  const parts = new PDFDataRangeTransport(bytes, null);
  let known = address();
  async function load(from: number, to: number): Promise<Uint8Array> {
    for (let attempt = 0; ; attempt++) {
      const answer = await fetch(await known, { headers: { range: `bytes=${from}-${to - 1}` } }).catch(
        () => null,
      );
      if (answer?.status === 206) return new Uint8Array(await answer.arrayBuffer());
      if (attempt === 2) throw new Error(texts.viewer.broken);
      if (answer?.status === 403) known = address();
      else await new Promise((resolve) => setTimeout(resolve, 1000));
    }
  }
  parts.requestDataRange = (from, to) => {
    load(from, to).then((part) => parts.onDataRange(from, part), onLost);
  };
  return parts;
}

export async function openPdf(source: File | Stored): Promise<PDFDocumentProxy> {
  const pdfjs = await import("pdfjs-dist/legacy/build/pdf.mjs");
  pdfjs.GlobalWorkerOptions.workerSrc = `${PARTS}pdf.worker.min.mjs`;
  const task = pdfjs.getDocument({
    ...(source instanceof File
      ? { data: await source.arrayBuffer() }
      : {
          range: partsOf(pdfjs, source),
          disableAutoFetch: true,
          disableStream: true,
          rangeChunkSize: 262_144,
        }),
    cMapUrl: `${PARTS}cmaps/`,
    standardFontDataUrl: `${PARTS}standard_fonts/`,
    wasmUrl: `${PARTS}wasm/`,
    iccUrl: `${PARTS}iccs/`,
  });
  try {
    return await task.promise;
  } catch (error) {
    await task.destroy();
    const name = error instanceof Error ? error.name : "";
    if (name === "PasswordException") {
      throw new UnreadablePdf(
        "This PDF is locked with a password. Please save it without one and add it again.",
      );
    }
    if (name === "InvalidPDFException") throw new UnreadablePdf(texts.upload.broken);
    throw error;
  }
}

export async function closePdf(pdf: PDFDocumentProxy): Promise<void> {
  await pdf.loadingTask.destroy();
}

/** Draws a page. `pixels` limits the size, because phones refuse very large pictures. */
export function draw(
  page: PDFPageProxy,
  canvas: HTMLCanvasElement,
  zoom: number,
  pixels: number,
): RenderTask {
  const full = page.getViewport({ scale: zoom });
  const scale = zoom * Math.min(1, pixels / Math.max(full.width, full.height));
  const viewport = page.getViewport({ scale });
  canvas.width = Math.floor(viewport.width);
  canvas.height = Math.floor(viewport.height);
  return page.render({ canvas, viewport });
}

let recognizer: Promise<Recognizer> | null = null;

function startRecognizer(): Promise<Recognizer> {
  recognizer ??= import("tesseract.js").then(
    ({ createWorker }) =>
      new Promise<Recognizer>((resolve, reject) => {
        createWorker("eng", 1, {
          workerPath: `${PARTS}ocr/worker.min.js`,
          corePath: `${PARTS}ocr`,
          langPath: `${PARTS}ocr`,
          workerBlobURL: false,
          errorHandler: reject,
        }).then(resolve, reject);
      }),
  );
  return recognizer;
}

/** Text recognition needs much memory, so it stops as soon as nobody waits for it. */
export function stopRecognizer(): void {
  void recognizer?.then(
    (worker) => worker.terminate(),
    () => null,
  );
  recognizer = null;
}

async function scan(page: PDFPageProxy): Promise<PageText> {
  const canvas = document.createElement("canvas");
  await draw(page, canvas, SCAN_ZOOM, SCAN_PIXELS).promise;
  const { width, height } = canvas;
  const worker = await startRecognizer();
  const { data } = await worker.recognize(canvas, {}, { blocks: true, text: false });
  canvas.width = 0; // gives the memory back at once
  const found = (data.blocks ?? []).flatMap((block) => block.paragraphs.flatMap(({ lines }) => lines));
  const lines = found
    .filter((line) => line.confidence > 35 && /[\p{L}\d]{2}/u.test(line.text))
    .map(({ text, bbox: { x0, y0, x1, y1 } }) => ({
      text: text.replace(/\s+/g, " ").trim(),
      box: [x0 / width, y0 / height, (x1 - x0) / width, (y1 - y0) / height] as PageText["lines"][0]["box"],
      size: ((y1 - y0) / height) * 0.8,
    }));
  return { page: page.pageNumber, lines, scanned: true };
}

/** Scans take seconds for each page. What was read stays on this device until the file is complete. */
const cacheName = (file: string) => `scan-${file}`;

export async function forgetScans(file?: string): Promise<void> {
  if (!("caches" in globalThis)) return;
  const names = file ? [cacheName(file)] : (await caches.keys()).filter((name) => name.startsWith("scan-"));
  await Promise.all(names.map((name) => caches.delete(name)));
}

async function scanOnce(page: PDFPageProxy, file: string): Promise<PageText> {
  const cache = "caches" in globalThis ? await caches.open(cacheName(file)) : null;
  const address = `/scan/${page.pageNumber}`;
  const known = await cache?.match(address);
  if (known) return known.json();
  const result = await scan(page);
  await cache?.put(address, Response.json(result)).catch(() => {});
  return result;
}

/** All pages with their lines. `onPage` is called after each one. */
export async function readPages(
  pdf: PDFDocumentProxy,
  file: string,
  onPage: (done: number, isScanned: boolean) => void,
  signal: AbortSignal,
): Promise<PageText[]> {
  const pages: PageText[] = [];
  const stopped = new Promise<never>((_, reject) =>
    signal.addEventListener("abort", () => reject(signal.reason)),
  );
  stopped.catch(() => {});
  try {
    for (let number = 1; number <= pdf.numPages; number += 1) {
      signal.throwIfAborted();
      const page = await pdf.getPage(number);
      const { width, height, transform } = page.getViewport({ scale: 1 });
      const { items } = await page.getTextContent();
      const pieces = items.filter((item): item is typeof item & Piece => "str" in item);
      const lines = linesOf(pieces, { width, height, transform });
      const isScan = needsScan(lines);
      pages.push(
        isScan
          ? await Promise.race([scanOnce(page, file), stopped])
          : { page: number, lines, scanned: false },
      );
      page.cleanup();
      onPage(number, isScan);
    }
  } finally {
    stopRecognizer();
  }
  return pages;
}
