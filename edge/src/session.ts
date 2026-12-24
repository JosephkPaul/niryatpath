/** The signed-in person. The token is the same as in the Python API (security.py): JWT, HS256, audience "niryat". */

import type { Person } from "../../web/src/files/contract.ts";
import { type Database, sql } from "./db.ts";
import type { Env } from "./env.ts";
import { Problem } from "./http.ts";

const COOKIE = "niryat_session";
const SESSION_SECONDS = 14 * 86_400;
const HEADER = encode(new TextEncoder().encode(JSON.stringify({ alg: "HS256", typ: "JWT" })));

function encode(bytes: Uint8Array): string {
  const base64 = btoa(String.fromCharCode(...bytes));
  return base64.replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
}

function decode(value: string): Uint8Array<ArrayBuffer> {
  const binary = atob(value.replaceAll("-", "+").replaceAll("_", "/"));
  return Uint8Array.from(binary, (char) => char.charCodeAt(0));
}

function hmacKey(secret: string): Promise<CryptoKey> {
  const bytes = new TextEncoder().encode(secret);
  return crypto.subtle.importKey("raw", bytes, { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
}

async function sign(secret: string, value: string): Promise<Uint8Array> {
  const bytes = new TextEncoder().encode(value);
  return new Uint8Array(await crypto.subtle.sign("HMAC", await hmacKey(secret), bytes));
}

/** A keyed fingerprint, for values that the database should not know. */
export async function fingerprint(secret: string, value: string): Promise<string> {
  const signature = await sign(secret, value);
  return Array.from(signature, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function createToken(person: string, secret: string, now = Date.now()): Promise<string> {
  const iat = Math.floor(now / 1000);
  const claims = { sub: person, iat, exp: iat + SESSION_SECONDS, aud: "niryat" };
  const content = `${HEADER}.${encode(new TextEncoder().encode(JSON.stringify(claims)))}`;
  return `${content}.${encode(await sign(secret, content))}`;
}

/** The id of the person, or null if the token is not ours or too old. */
export async function readToken(token: string, secret: string, now = Date.now()): Promise<string | null> {
  const [header, claims, signature, ...rest] = token.split(".");
  // Only our own header is accepted, so a token cannot choose a weaker way to be checked.
  if (header !== HEADER || !claims || !signature || rest.length > 0) return null;
  try {
    const content = new TextEncoder().encode(`${header}.${claims}`);
    const key = await hmacKey(secret);
    if (!(await crypto.subtle.verify("HMAC", key, decode(signature), content))) return null;
    const { sub, exp, aud } = JSON.parse(new TextDecoder().decode(decode(claims)));
    const isValid = aud === "niryat" && typeof exp === "number" && exp > now / 1000;
    return isValid && typeof sub === "string" ? sub : null;
  } catch {
    return null; // not base64 or not JSON
  }
}

/** The header that signs somebody in. Without a token it signs them out. */
export function sessionCookie(request: Request, token = ""): Record<string, string> {
  const secure = new URL(request.url).protocol === "https:" ? "; Secure" : "";
  const seconds = token ? SESSION_SECONDS : 0;
  return { "set-cookie": `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${seconds}${secure}` };
}

function tokenOf(request: Request): string {
  const cookies = (request.headers.get("cookie") ?? "").split(/;\s*/);
  return cookies.find((cookie) => cookie.startsWith(`${COOKIE}=`))?.slice(COOKIE.length + 1) ?? "";
}

/** Browsers never add this header by themselves, so its presence proves that our own page sent the request. */
export function refuseOtherSites(request: Request): void {
  if (request.method === "GET" || request.method === "HEAD" || request.headers.has("x-niryat-client")) return;
  throw new Problem(403, "forbidden", "This request did not come from the NiryatPath web app.");
}

/** Whoever was removed has no row any more, so an old token is worth nothing. */
export async function currentPerson(request: Request, env: Env, db: Database): Promise<Person> {
  const id = await readToken(tokenOf(request), env.JWT_SECRET);
  const person =
    id &&
    (await db.row<Person>(
      null,
      sql`SELECT id, email, name, is_staff FROM users WHERE id = ${id}::uuid AND is_active`,
    ));
  if (!person) throw new Problem(401, "unauthorized", "Please sign in first.");
  return person;
}
