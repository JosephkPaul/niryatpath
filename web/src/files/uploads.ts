/**
 * Brings PDFs into the app: the PDF goes to the storage, and its passages to the search. One file after the other, because
 * reading needs much memory. It goes on while people ask questions, but only as long as the page is open.
 */

import { useSyncExternalStore } from "react";
import { ApiError } from "~/api/client";
import { files } from "./api";
import { LIMITS, type OwnFile } from "./contract";
import { cut } from "./cut.ts";
import { closePdf, forgetScans, openPdf, readPages, UnreadablePdf } from "./read";
import { texts } from "./texts";

export interface Upload {
  key: string;
  name: string;
  phase: "waiting" | "reading" | "saving" | "failed";
  /** Between 0 and 1. */
  progress: number;
  page: number;
  pages: number;
  /** Scanned pages take seconds and not milliseconds, so people should know. */
  isScan: boolean;
  problem: string;
}

interface Job {
  key: string;
  file: File;
  stop: AbortController;
}

const PAUSES = [1000, 4000, 10_000];

let uploads: readonly Upload[] = [];
const listeners = new Set<() => void>();
const queue: Job[] = [];
const jobs = new Map<string, Job>();
let isRunning = false;
/** PDFs of this visit, by the id of their file. They open without using up the monthly traffic. */
export const localFiles = new Map<string, File>();

function publish(next: readonly Upload[]): void {
  uploads = next;
  for (const listener of listeners) listener();
}

function change(key: string, part: Partial<Upload>): void {
  publish(uploads.map((upload) => (upload.key === key ? { ...upload, ...part } : upload)));
}

export function useUploads(): readonly Upload[] {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => uploads,
  );
}

/** `known` are the files of the person, to go on with an unfinished one. `onChange` is called when the list is old. */
export function addFiles(list: Iterable<File>, known: () => OwnFile[], onChange: () => void): void {
  for (const file of list) {
    const isInWork = [...jobs.values()].some(
      (other) => other.file.name === file.name && other.file.size === file.size,
    );
    if (isInWork) continue;
    const job: Job = { key: crypto.randomUUID(), file, stop: new AbortController() };
    const problem = refusalOf(file, known());
    const phase = problem ? "failed" : "waiting";
    publish([
      ...uploads,
      { key: job.key, name: file.name, phase, progress: 0, page: 0, pages: 0, isScan: false, problem },
    ]);
    if (problem) continue;
    jobs.set(job.key, job);
    queue.push(job);
  }
  void run(known, onChange);
}

export function dismiss(key: string): void {
  jobs.get(key)?.stop.abort();
  jobs.delete(key);
  const place = queue.findIndex((job) => job.key === key);
  if (place >= 0) queue.splice(place, 1);
  publish(uploads.filter((upload) => upload.key !== key));
}

/** Signing out ends everything that belongs to the person. */
export async function forgetUploads(): Promise<void> {
  for (const { key } of uploads) dismiss(key);
  localFiles.clear();
  await forgetScans();
}

function refusalOf(file: File, known: OwnFile[]): string {
  if (!/\.pdf$/i.test(file.name) && file.type !== "application/pdf") return texts.upload.onlyPdf;
  if (file.size > LIMITS.bytes) return texts.upload.tooLarge;
  if (file.size === 0) return texts.upload.empty;
  const isThere = known.some(
    ({ name, bytes, status }) => name === file.name && bytes === file.size && status === "ready",
  );
  return isThere ? texts.upload.known : "";
}

async function run(known: () => OwnFile[], onChange: () => void): Promise<void> {
  if (isRunning) return;
  isRunning = true;
  // A phone that switches its screen off also stops the page.
  const awake = await navigator.wakeLock?.request("screen").catch(() => null);
  addEventListener("beforeunload", warn);
  try {
    for (let job = queue.shift(); job; job = queue.shift()) {
      try {
        await bring(job, known(), onChange);
        dismiss(job.key);
      } catch (error) {
        jobs.delete(job.key); // so that the same file can be tried again
        if (!job.stop.signal.aborted) change(job.key, { phase: "failed", problem: wordsFor(error) });
      }
      onChange();
    }
  } finally {
    isRunning = false;
    removeEventListener("beforeunload", warn);
    await awake?.release();
  }
}

function warn(event: BeforeUnloadEvent): void {
  event.preventDefault();
}

function wordsFor(error: unknown): string {
  if (error instanceof ApiError || error instanceof UnreadablePdf) return error.message;
  console.error(error);
  return texts.upload.unknown;
}

async function bring({ key, file, stop }: Job, known: OwnFile[], onChange: () => void): Promise<void> {
  const { signal } = stop;
  change(key, { phase: "reading" });
  const pdf = await openPdf(file);
  try {
    const pages = pdf.numPages;
    if (pages > LIMITS.pages) throw new UnreadablePdf(texts.upload.tooLong(pages));
    change(key, { pages });
    const unfinished = known.find(
      ({ name, bytes, status }) => name === file.name && bytes === file.size && status === "reading",
    );
    const ticket = unfinished
      ? await files.again(unfinished.id)
      : await files.create({ name: file.name, bytes: file.size, pages });
    const { id } = ticket.file;
    localFiles.set(id, file);
    onChange();

    // The PDF travels while its pages are read. A problem with it is reported at the end.
    const sent = store(id, file, ticket.upload_url, signal).then(
      () => null,
      (error: unknown) => error,
    );
    const read = await readPages(
      pdf,
      id,
      (page, isScan) => change(key, { page, isScan, progress: page / pages }),
      signal,
    );
    const passages = cut(read);
    change(key, { phase: "saving", progress: 0 });
    for (let start = ticket.file.passages; start < passages.length; ) {
      signal.throwIfAborted();
      const batch = passages.slice(start, start + LIMITS.batch);
      ({ passages: start } = await patiently(() => files.addPassages(id, start, batch), signal));
      change(key, { progress: start / passages.length });
    }
    const problem = await sent;
    if (problem) throw problem;
    await patiently(() => files.finish(id, passages.length), signal);
    await forgetScans(id);
  } finally {
    await closePdf(pdf);
  }
}

/** Sends the PDF directly to the storage. An empty address means that it is already there. */
async function store(id: string, file: File, address: string, signal: AbortSignal): Promise<void> {
  let url = address;
  await patiently(async () => {
    if (!url) return;
    const answer = await fetch(url, { method: "PUT", body: file, signal }).catch(() => null);
    if (answer?.ok) return;
    signal.throwIfAborted();
    ({ upload_url: url } = await files.again(id)); // the old address may have become invalid
    throw new ApiError(0, "offline", texts.upload.notSent);
  }, signal);
}

/** A mobile connection breaks for some seconds. Only problems that can get better by themselves are tried again. */
async function patiently<T>(work: () => Promise<T>, signal: AbortSignal): Promise<T> {
  for (const pause of PAUSES) {
    try {
      return await work();
    } catch (error) {
      signal.throwIfAborted();
      if (!(error instanceof ApiError) || (error.status !== 0 && error.status < 500)) throw error;
      await new Promise((later) => setTimeout(later, pause));
    }
  }
  return work();
}

/** After a file was deleted, nothing of it may stay in this page. */
export async function forgetLocal(id: string): Promise<void> {
  localFiles.delete(id);
  await forgetScans(id);
}
