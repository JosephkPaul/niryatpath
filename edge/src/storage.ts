/** The PDFs. They travel between browser and storage directly, with addresses that are valid for some minutes. */

import { AwsClient } from "aws4fetch";
import type { Env } from "./env.ts";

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
      const answer = await this.#client.fetch(this.#address(owner, file), {
        method: "HEAD",
        cache: "no-store",
      });
      if (answer.ok) return Number(answer.headers.get("content-length"));
    }
    return null;
  }

  async remove(owner: string, file: string): Promise<void> {
    const answer = await this.#client.fetch(this.#address(owner, file), { method: "DELETE" });
    if (!answer.ok && answer.status !== 404) throw new Error(`The storage kept a file: ${answer.status}`);
  }
}
