/** The whole live version for tests: the real Worker in Cloudflare's runtime, with a real PostgreSQL behind it. */

import { randomUUID } from "node:crypto";
import { mkdtemp, readdir, rm, utimes } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { TestHarness } from "wrangler";
import type { FileAnswer, FileSource, OwnFile, Passage, UploadTicket } from "../../web/src/files/contract.ts";
import { type Local, startLocal } from "../dev/local.ts";
import { fakeModel, type Model } from "../dev/models.ts";
import { LOCAL_SECRETS, type LocalVars, startWorker } from "../dev/worker.ts";
import { createToken } from "../src/session.ts";

export interface Guest {
  id: string;
  /** Calls the API as this person. */
  call: (method: string, path: string, body?: unknown) => Promise<Response>;
}

export interface App {
  local: Local;
  worker: TestHarness;
  /** What the models answer. A test may change it. */
  model: { current: Model };
  join: (name: string, isStaff?: boolean) => Promise<Guest>;
  call: (method: string, path: string, body?: unknown, headers?: Record<string, string>) => Promise<Response>;
  /** This person's PDFs in the storage. */
  stored: (guest: Guest) => Promise<string[]>;
  /** Makes every stored PDF two days old. */
  age: () => Promise<void>;
  close: () => Promise<void>;
}

export async function startApp(vars: Omit<LocalVars, "LOCAL_URL"> = {}): Promise<App> {
  const folder = await mkdtemp(join(tmpdir(), "niryat-edge-"));
  const model = { current: fakeModel };
  const local = await startLocal({
    folder,
    isTemporary: true,
    model: (name, input, response) => model.current(name, input, response),
  });
  const worker = await startWorker({ LOCAL_URL: local.url, ...vars });
  const { url } = await worker.listen();

  const call: App["call"] = (method, path, body, headers = {}) =>
    fetch(new URL(`/api/v1/${path}`, url), {
      method,
      headers: { "x-niryat-client": "web", ...headers },
      body: body === undefined ? null : JSON.stringify(body),
    });

  const pdfs = async () =>
    (await readdir(folder, { recursive: true })).filter((name) => name.endsWith(".pdf"));

  return {
    local,
    worker,
    model,
    call,
    async join(name, isStaff = false) {
      const id = randomUUID();
      const email = `${name.toLowerCase()}@example.com`;
      await local.db.query("INSERT INTO users VALUES ($1, $2, '!', $3, 'en', true, $4, now())", [
        id,
        email,
        name,
        isStaff,
      ]);
      const cookie = `niryat_session=${await createToken(id, LOCAL_SECRETS.JWT_SECRET)}`;
      return { id, call: (method, path, body) => call(method, path, body, { cookie }) };
    },
    stored: async (guest) => (await pdfs()).filter((name) => name.includes(guest.id)),
    async age() {
      const past = new Date(Date.now() - 2 * 86_400_000);
      for (const name of await pdfs()) await utimes(join(folder, name), past, past);
    },
    async close() {
      await worker.close();
      await local.close();
      await rm(folder, { recursive: true, force: true });
    },
  };
}

export const passage = (page: number, text: string, more: Partial<Passage> = {}): Passage => ({
  page,
  heading: "",
  text,
  boxes: [[0.1, 0.2, 0.8, 0.1]],
  scanned: false,
  ...more,
});

export const PDF = "%PDF-1.7 not really";

export async function ok<T>(answer: Promise<Response>): Promise<T> {
  const response = await answer;
  if (!response.ok) throw new Error(`${response.status} ${await response.text()}`);
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}

/** The status and the text that the person reads. */
export async function refusal(answer: Promise<Response>): Promise<[number, string]> {
  const response = await answer;
  return [response.status, ((await response.json()) as { detail: string }).detail];
}

/** The whole way of a file: announce it, send it, send its passages, finish. */
export async function upload(guest: Guest, name: string, passages: Passage[]): Promise<OwnFile> {
  const { file, upload_url } = await ok<UploadTicket>(
    guest.call("POST", "files", { name, bytes: PDF.length, pages: 20 }),
  );
  const sent = await fetch(upload_url, { method: "PUT", body: PDF });
  if (!sent.ok) throw new Error(`The storage refused the file: ${sent.status}`);
  await ok(guest.call("POST", `files/${file.id}/passages`, { start: 0, passages }));
  return ok<OwnFile>(guest.call("POST", `files/${file.id}/ready`, { passages: passages.length }));
}

export interface Reply {
  events: string[];
  sources: FileSource[];
  answer: FileAnswer;
}

export async function ask(guest: Guest, question: string, more: object = {}): Promise<Reply> {
  const response = await guest.call("POST", "questions", { question, official: false, ...more });
  if (!response.ok) throw new Error(`${response.status} ${await response.text()}`);
  const blocks = (await response.text()).split("\n\n").filter(Boolean);
  const named = blocks.map((block) => {
    const [, name = "words", data = ""] = /^(?:event: (\w+)\n)?data: (.*)$/s.exec(block) ?? [];
    return { name, data };
  });
  const dataOf = (name: string) => JSON.parse(named.find((event) => event.name === name)?.data ?? "null");
  return {
    events: [...new Set(named.map(({ name }) => name))],
    sources: dataOf("sources"),
    answer: dataOf("answer"),
  };
}
