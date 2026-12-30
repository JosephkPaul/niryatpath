/** Small helpers around requests and answers. */

/** Answers belong to one person, so no computer in between and no browser may keep them. */
export const PRIVATE = { "cache-control": "no-store", "x-content-type-options": "nosniff" };

/** An error that people may read. It becomes a problem document (RFC 9457), like the errors of the Python API. */
export class Problem extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, detail: string) {
    super(detail);
    this.status = status;
    this.code = code;
  }

  toResponse(): Response {
    const body = { type: `/problems/${this.code}`, status: this.status, detail: this.message };
    return Response.json(body, {
      status: this.status,
      headers: { ...PRIVATE, "content-type": "application/problem+json" },
    });
  }
}

/** Something took too long. It may still come, but nobody waits for it. */
export class Late extends Error {}

/** Ends a wait that would never end: another service can keep a connection open and say nothing. */
export async function within<T>(seconds: number, work: Promise<T>, what: string): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Late(`${what} did not answer within ${seconds} s.`)), seconds * 1000);
  });
  return Promise.race([work, late]).finally(() => clearTimeout(timer));
}

export const notFound = (what: string) => new Problem(404, "not_found", `This ${what} does not exist.`);
export const invalid = (detail: string) => new Problem(422, "invalid_input", detail);
export const limitReached = (detail: string) => new Problem(429, "limit_reached", detail);

export function json(
  body: unknown,
  init: { status?: number; headers?: Record<string, string> } = {},
): Response {
  return Response.json(body, { status: init.status ?? 200, headers: { ...PRIVATE, ...init.headers } });
}

export const done = (headers: Record<string, string> = {}) =>
  new Response(null, { status: 204, headers: { ...PRIVATE, ...headers } });

/** Far more than twelve passages with their places on the page, and far less than the memory of a Worker (128 MB). */
const LONGEST_REQUEST = 256 * 1024;

/**
 * Reads the content, and stops as soon as it is too long. The announced length is not enough, because a visitor can leave it out.
 * Without this limit, somebody who has not even signed in could send 100 MB again and again.
 */
async function contentOf(request: Request): Promise<string> {
  const decoder = new TextDecoder();
  let content = "";
  let size = 0;
  for await (const part of request.body ?? []) {
    size += part.byteLength;
    if (size > LONGEST_REQUEST) throw new Problem(413, "too_large", "This is too much at once.");
    content += decoder.decode(part, { stream: true });
  }
  return content;
}

export async function readJson<T>(request: Request): Promise<Partial<T>> {
  const body = jsonOf(await contentOf(request));
  if (typeof body !== "object" || body === null) throw invalid("The request has no readable content.");
  return body as Partial<T>;
}

function jsonOf(content: string): unknown {
  try {
    return JSON.parse(content);
  } catch {
    return null;
  }
}

/** A trimmed text of a sensible length. */
export function text(value: unknown, name: string, longest: number): string {
  const clean = typeof value === "string" ? value.trim() : "";
  if (!clean) throw invalid(`Please fill in: ${name}.`);
  if (clean.length > longest) throw invalid(`Too long: ${name}. The limit is ${longest} characters.`);
  return clean;
}

export function whole(value: unknown, name: string, least: number, most: number): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < least || value > most) {
    throw invalid(`Not possible: ${name}. It has to be between ${least} and ${most}.`);
  }
  return value;
}

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

export function uuid(value: unknown, name: string): string {
  if (typeof value !== "string" || !UUID.test(value)) throw notFound(name);
  return value;
}
