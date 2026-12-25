/**
 * A small typed client. All paths, inputs and results come from the OpenAPI document of our API, so a renamed field
 * in Python is a compile error here. Run `npm run types` after a change of the API.
 */

import type { components, paths } from "./schema";

export type Schema = components["schemas"];

type Method = "get" | "post" | "put" | "delete";
type Operation<P extends keyof paths, M extends Method> = NonNullable<paths[P][M]>;

/** Only the paths that support the method, so `api.get("/api/v1/savings")` does not compile. */
type PathWith<M extends Method> = {
  [P in keyof paths]: [Operation<P, M>] extends [never] ? never : P;
}[keyof paths];

type JsonOf<T> = T extends { content: { "application/json": infer Body } } ? Body : undefined;
/** Recordings and files travel as they are, everything else as JSON. */
type BodyOf<Content> = Content extends { "application/json": infer Body }
  ? Body
  : Content extends { "multipart/form-data": unknown }
    ? FormData
    : Blob;
type Output<Op> = Op extends { responses: infer R } ? JsonOf<R[keyof R & (200 | 201 | 202 | 204)]> : never;

type Input<Op> = { signal?: AbortSignal } & (Op extends { parameters: { path: infer Path } }
  ? { path: Path }
  : unknown) &
  (Op extends { parameters: { query: infer Query } }
    ? { query: Query }
    : Op extends { parameters: { query?: infer Query } }
      ? { query?: Query }
      : unknown) &
  (Op extends { requestBody: { content: infer Content } } ? { body: BodyOf<Content> } : unknown);

/** The input may only be left out if nothing in it is required. */
type Arguments<I> = Record<never, never> extends I ? [input?: I] : [input: I];

export interface FieldError {
  field: string;
  message: string;
}

/** Problem documents of the API (RFC 9457) and network failures. `message` can be shown to people. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: FieldError[];

  constructor(status: number, code: string, message: string, fields: FieldError[] = []) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
  }

  static async from(response: Response): Promise<ApiError> {
    const body = await response.json().catch(() => ({}));
    const code = String(body.type ?? "").replace("/problems/", "") || "http_error";
    // Without a problem document the answer came from something in front of the API, for example during an update.
    const detail = body.detail ?? "The service is not available at the moment. Please try again in a minute.";
    return new ApiError(response.status, code, detail, body.errors ?? []);
  }
}

/**
 * CloudFront signs its requests to our function in AWS and has to know the hash of the content for that. Browsers offer
 * the calculation only on https and on localhost, and nobody needs it anywhere else.
 */
async function contentHash(content: string | Blob): Promise<Record<string, string>> {
  if (!globalThis.crypto?.subtle) return {};
  const bytes = typeof content === "string" ? new TextEncoder().encode(content) : await content.arrayBuffer();
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  const hex = Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, "0")).join("");
  return { "x-amz-content-sha256": hex };
}

/**
 * The content and its type. The browser knows the type of a recording. It also chooses the boundary between the parts of
 * a form, but too late for the hash. So behind CloudFront, which only speaks https, the form is packed here.
 */
async function packed(body: unknown): Promise<{ content: string | Blob | FormData; type?: string | null }> {
  if (body instanceof Blob) return { content: body };
  if (!(body instanceof FormData)) return { content: JSON.stringify(body), type: "application/json" };
  if (location.protocol !== "https:") return { content: body };
  const form = new Response(body);
  return { type: form.headers.get("content-type"), content: await form.blob() };
}

/** The live version shows its form to sign in when a session has ended. */
export const session = new EventTarget();

export async function send(
  method: Method,
  url: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<Response> {
  const sent = body === undefined ? null : await packed(body);
  const hash =
    method === "get" || sent?.content instanceof FormData ? {} : await contentHash(sent?.content ?? "");
  let response: Response;
  try {
    response = await fetch(url, {
      method: method.toUpperCase(),
      // The API refuses changes without this header, which protects the session cookie against other websites.
      headers: {
        "x-niryat-client": "web",
        ...(sent?.type ? { "content-type": sent.type } : {}),
        ...hash,
      },
      body: sent?.content ?? null,
      signal: signal ?? null,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "offline", "The server cannot be reached. Check your connection and try again.");
  }
  if (response.status === 401) session.dispatchEvent(new Event("ended"));
  if (!response.ok) throw await ApiError.from(response);
  return response;
}

interface AnyInput {
  path?: Record<string, unknown>;
  query?: Record<string, unknown>;
  body?: unknown;
  signal?: AbortSignal;
}

export function buildUrl(template: string, { path = {}, query = {} }: AnyInput): string {
  const url = template.replace(/\{(\w+)\}/g, (_, name: string) => encodeURIComponent(String(path[name])));
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  return search.size > 0 ? `${url}?${search}` : url;
}

function caller<M extends Method>(method: M) {
  return async <P extends PathWith<M>>(
    path: P,
    ...[input]: Arguments<Input<Operation<P, M>>>
  ): Promise<Output<Operation<P, M>>> => {
    const { body, signal, ...rest } = (input ?? {}) as AnyInput;
    const response = await send(method, buildUrl(path, rest), body, signal);
    return (response.status === 204 ? undefined : await response.json()) as Output<Operation<P, M>>;
  };
}

export const api = {
  get: caller("get"),
  post: caller("post"),
  put: caller("put"),
  delete: caller("delete"),
};
