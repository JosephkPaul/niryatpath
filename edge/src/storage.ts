/** The PDFs. They travel between browser and storage directly, with addresses that are valid for some minutes. */

import { AwsClient } from "aws4fetch";
import type { Env } from "./env.ts";
import { within } from "./http.ts";

const UPLOAD_SECONDS = 600;
const READ_SECONDS = 900;

export class Storage {
  readonly #client: AwsClient;
  readonly #folder: string;

  constructor(env: Env) {
    this.#client = new AwsClient({
      accessKeyId: env.STORAGE_KEY_ID,
      secretAccessKey: env.STORAGE_SECRET,
      service: "s3",
      region: env.STORAGE_REGION,
      retries: 2,
    });
    const endpoint = env.LOCAL_URL ? `${env.LOCAL_URL}/storage` : env.STORAGE_ENDPOINT;
    this.#folder = `${endpoint}/${env.STORAGE_BUCKET}`;
  }

  #address(owner: string, file: string): string {
    return `${this.#folder}/${owner}/${file}.pdf`;
  }

  /** The size is part of the signature, so nobody can announce a small file and send a large one. */
  uploadUrl(owner: string, file: string, bytes: number): Promise<string> {
    const headers = { "content-length": String(bytes) };
    return this.#signed("PUT", this.#address(owner, file), UPLOAD_SECONDS, headers);
  }

  readUrl(owner: string, file: string): Promise<string> {
    return this.#signed("GET", this.#address(owner, file), READ_SECONDS, {});
  }

  async #signed(method: string, address: string, seconds: number, headers: Record<string, string>) {
    const url = `${address}?X-Amz-Expires=${seconds}`;
    const signed = await this.#client.sign(url, {
      method,
      headers,
      aws: { signQuery: true, allHeaders: true },
    });
    return signed.url;
  }

  /** The size of the stored file, or null if it never arrived. */
  async size(owner: string, file: string): Promise<number | null> {
    // Cloudflare's cache keeps PDFs, and turns the first HEAD for a new one into a GET. Then the signature is wrong. So the
    // cache is left out, and a refusal is not believed before the second time.
    for (let attempt = 0; attempt < 2; attempt++) {
      const answer = await this.#ask("HEAD", this.#address(owner, file));
      if (answer.ok) return Number(answer.headers.get("content-length"));
      if (answer.status !== 403 && answer.status !== 404)
        throw new Error(`The storage failed: ${answer.status}`);
    }
    return null;
  }

  async remove(owner: string, file: string): Promise<void> {
    const answer = await this.#ask("DELETE", this.#address(owner, file));
    if (!answer.ok && answer.status !== 404) throw new Error(`The storage kept a file: ${answer.status}`);
  }

  #ask(method: string, address: string): Promise<Response> {
    return within(15, this.#client.fetch(address, { method, cache: "no-store" }), "The storage");
  }

  /** The first thousand PDFs. Twelve people with 40 files each have fewer. */
  async list(): Promise<{ owner: string; file: string; changed: number; bytes: number }[]> {
    const answer = await this.#ask("GET", `${this.#folder}?list-type=2&max-keys=1000`);
    if (!answer.ok) throw new Error(`The storage did not list its files: ${answer.status}`);
    const [, ...entries] = (await answer.text()).split("<Key>");
    return entries.flatMap((entry) => {
      const [, owner, file] = /^([\da-f-]{36})\/([\da-f-]{36})\.pdf</.exec(entry) ?? [];
      const [, changed = ""] = /<LastModified>([^<]+)</.exec(entry) ?? [];
      const [, bytes] = /<Size>(\d+)</.exec(entry) ?? [];
      return owner && file && changed
        ? [{ owner, file, changed: Date.parse(changed), bytes: Number(bytes) }]
        : [];
    });
  }
}
