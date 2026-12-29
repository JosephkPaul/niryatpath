/**
 * What an attacker would try. The first part walks through every address of the service with every kind of visitor. A new
 * address without a line in ACCESS makes the first test fail, so nobody can forget to think about it.
 */

import { readFile } from "node:fs/promises";
import { join } from "node:path";
import * as fc from "fast-check";
import { afterAll, beforeAll, beforeEach, describe, expect, test } from "vitest";
import type { FileAnswer, OwnFile, UploadTicket } from "../../web/src/files/contract.ts";
import { LOCAL_SECRETS } from "../dev/worker.ts";
import { createToken, sessionCookie } from "../src/session.ts";
import { type App, ask, type Guest, ok, passage, startApp, upload } from "./app.ts";

let app: App;
let asha: Guest;
let mallory: Guest;
let owner: Guest;
let file: OwnFile;
let answer: FileAnswer;

beforeAll(async () => {
  app = await startApp();
}, 60_000);
afterAll(() => app.close());

beforeEach(async () => {
  await app.local.db.exec("DELETE FROM users; DELETE FROM counters; DELETE FROM sign_in_codes;");
  [asha, mallory, owner] = [await app.join("Asha"), await app.join("Mallory"), await app.join("Owner", true)];
  file = await upload(asha, "Law.pdf", [passage(3, "The exporter keeps the records for three years.")]);
  ({ answer } = await ask(asha, "How long are the records kept?"));
});

/** What a stranger who has signed in gets for something that belongs to Asha. */
const ACCESS: Record<string, { path?: () => string; body?: unknown; stranger: number }> = {
  "GET auth/me": { stranger: 200 },
  "DELETE auth/me": { stranger: 204 },
  "GET choice": { stranger: 200 },
  "POST choice": { body: { may_read: false }, stranger: 200 },
  "GET files": { stranger: 200 },
  "POST files": { body: { name: "A.pdf", bytes: 5, pages: 1 }, stranger: 201 },
  "POST files/*/upload": { path: () => `files/${file.id}/upload`, stranger: 404 },
  "POST files/*/passages": {
    path: () => `files/${file.id}/passages`,
    body: { start: 1, passages: [passage(4, "The exporter keeps nothing.")] },
    stranger: 404,
  },
  "POST files/*/ready": { path: () => `files/${file.id}/ready`, body: { passages: 1 }, stranger: 404 },
  "POST files/*/open": { path: () => `files/${file.id}/open`, stranger: 404 },
  "DELETE files/*": { path: () => `files/${file.id}`, stranger: 404 },
  "POST questions": { body: { question: "How long?", official: false }, stranger: 200 },
  "GET questions": { stranger: 200 },
  // Both answer as if nothing was there. The test below looks that nothing was shown or deleted.
  "GET questions/*": { path: () => `questions/${answer.conversation_id}`, stranger: 200 },
  "DELETE questions/*": { path: () => `questions/${answer.conversation_id}`, stranger: 204 },
  "GET people": { stranger: 403 },
  "POST people": { body: { email: "friend@example.com", name: "Friend" }, stranger: 403 },
  "POST people/*/invitation": { path: () => `people/${asha.id}/invitation`, stranger: 403 },
  "DELETE people/*": { path: () => `people/${asha.id}`, stranger: 403 },
  "GET services": { stranger: 403 },
  "GET tools": { stranger: 200 },
};
const routes = Object.entries(ACCESS).map(([route, rule]) => {
  const [method = "", path = ""] = route.split(" ");
  return { route, method, path: rule.path ?? (() => path), body: rule.body, stranger: rule.stranger };
});

describe("who may do what", () => {
  test("every address of the service has a line in the table", async () => {
    const source = await readFile(join(import.meta.dirname, "../src/index.ts"), "utf-8");
    const [, table = ""] = /const ROUTES[^{]*\{\n(.*?)\n\};/s.exec(source) ?? [];
    const known = Array.from(table.matchAll(/^ {2}"([A-Z]+ [^"]+)":/gm), ([, route]) => route);
    expect(known.length).toBeGreaterThan(10);
    expect(Object.keys(ACCESS).sort()).toEqual(known.sort());
  });

  test.each(routes)("$route is closed without a session", async ({ method, path, body }) => {
    expect((await app.call(method, path(), body)).status).toBe(401);
  });

  test.each(routes)("$route shows a stranger nothing of Asha", async ({ method, path, body, stranger }) => {
    const response = await mallory.call(method, path(), body);
    const text = await response.text();
    expect(response.status).toBe(stranger);
    for (const secret of ["three years", file.id, asha.id, "asha@example.com"])
      expect(text).not.toContain(secret);
    // And everything is still there.
    expect(await ok(asha.call("GET", `questions/${answer.conversation_id}`))).toHaveLength(1);
    expect(await ok(asha.call("GET", "files"))).toMatchObject({ files: [{ id: file.id, passages: 1 }] });
  });

  test.each(routes.filter(({ method }) => method !== "GET"))(
    "$route does not work from another website",
    async ({ method, path, body }) => {
      const { url } = await app.worker.listen();
      const cookie = `niryat_session=${await createToken(asha.id, LOCAL_SECRETS.JWT_SECRET)}`;
      // A form or a script of another page sends the cookie, but cannot add our header without asking first.
      const response = await fetch(new URL(`/api/v1/${path()}`, url), {
        method,
        headers: { cookie, "content-type": "text/plain" },
        body: body === undefined ? null : JSON.stringify(body),
      });
      expect(response.status).toBe(403);
    },
  );

  test("another website may not ask whether it could add the header", async () => {
    const { url } = await app.worker.listen();
    const response = await fetch(new URL("/api/v1/files", url), {
      method: "OPTIONS",
      headers: {
        origin: "https://evil.example",
        "access-control-request-method": "POST",
        "access-control-request-headers": "x-niryat-client",
      },
    });
    expect(response.headers.get("access-control-allow-origin")).toBeNull();
    expect(response.headers.get("access-control-allow-headers")).toBeNull();
  });

  test("the operator sees who is invited, but no files", async () => {
    expect((await owner.call("POST", `files/${file.id}/open`)).status).toBe(404);
    expect(await ok(owner.call("GET", `questions/${answer.conversation_id}`))).toEqual([]);
  });
});

describe("a session", () => {
  const part = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const status = async (token: string) =>
    (await app.call("GET", "files", undefined, { cookie: `niryat_session=${token}` })).status;
  const secret = LOCAL_SECRETS.JWT_SECRET;
  const inAnHour = Math.floor(Date.now() / 1000) + 3600;

  test("works only when it is ours", async () => {
    const real = await createToken(asha.id, secret);
    const [header = "", claims = "", signature = ""] = real.split(".");
    expect(await status(real)).toBe(200);
    const forged = {
      "without a signature": `${part({ alg: "none", typ: "JWT" })}.${claims}.`,
      "with an empty signature": `${header}.${claims}.`,
      "with another algorithm": `${part({ alg: "HS512", typ: "JWT" })}.${claims}.${signature}`,
      "signed with another key": await createToken(asha.id, "another-secret-that-is-just-as-long-0123456789"),
      "with another person": `${header}.${part({ sub: owner.id, exp: inAnHour, aud: "niryat" })}.${signature}`,
      "with a part too many": `${real}.${signature}`,
      "that is nonsense": "a.b.c",
    };
    for (const [name, token] of Object.entries(forged)) expect(await status(token), name).toBe(401);
  });

  test("ends after two weeks", async () => {
    const day = 86_400_000;
    expect(await status(await createToken(asha.id, secret, Date.now() - 13 * day))).toBe(200);
    expect(await status(await createToken(asha.id, secret, Date.now() - 15 * day))).toBe(401);
  });

  test("ends when the person is locked out", async () => {
    await app.local.db.query("UPDATE users SET is_active = false WHERE id = $1", [asha.id]);
    expect((await asha.call("GET", "files")).status).toBe(401);
  });

  test("cannot be read by scripts, and goes only over an encrypted line", () => {
    const { "set-cookie": cookie } = sessionCookie(new Request("https://app.example/"), "token");
    expect(cookie).toContain("HttpOnly");
    expect(cookie).toContain("SameSite=Lax");
    expect(cookie).toContain("Secure");
  });
});

describe("what people type", () => {
  const COMMANDS = [
    "'; DROP TABLE files; --",
    "' OR '1'='1",
    "$1); DELETE FROM users; --",
    "\\'; SELECT pg_sleep(5); --",
    "%' UNION SELECT email, code_hash FROM sign_in_codes --",
  ];

  test.each(COMMANDS)("is never a command for the database: %s", async (text) => {
    await upload(asha, text, [passage(1, text, { heading: text })]);
    const reply = await ask(asha, `Article 3.${text} records`);
    expect(reply.answer.question).toContain(text);
    const { files } = await ok<{ files: OwnFile[] }>(asha.call("GET", "files"));
    expect(files.map(({ name }) => name)).toContain(text);
    expect((await app.local.db.query("SELECT FROM users")).rows).toHaveLength(3);
  });

  test("is saved as it is, and the page shows it as text", async () => {
    const script = "<img src=x onerror=alert(1)><script>alert(2)</script>";
    const reply = await ask(asha, script);
    expect(reply.answer.question).toBe(script);
    const response = await asha.call("GET", "questions");
    expect(response.headers.get("content-type")).toContain("application/json");
    expect(response.headers.get("x-content-type-options")).toBe("nosniff");
  });

  test("does not reach the path of a file in the storage", async () => {
    const body = { name: "../../../etc/passwd", bytes: 5, pages: 1 };
    const { upload_url } = await ok<UploadTicket>(asha.call("POST", "files", body));
    expect(new URL(upload_url).pathname).toMatch(/^\/storage\/niryatpath\/[\da-f-]{36}\/[\da-f-]{36}\.pdf$/);
  });
});

describe("answers of the service", () => {
  test("are kept by no computer on the way", async () => {
    for (const path of ["files", "questions", "auth/me"]) {
      expect((await asha.call("GET", path)).headers.get("cache-control"), path).toBe("no-store");
    }
  });

  test("say nothing about the inside when something breaks", async () => {
    await app.local.db.exec("ALTER TABLE file_answers RENAME TO hidden");
    try {
      const response = await asha.call("GET", "questions");
      const text = await response.text();
      expect(response.status).toBe(500);
      expect(text).toContain("Something went wrong");
      expect(text).not.toMatch(/file_answers|relation|SELECT|\bat \w+ \(/);
    } finally {
      await app.local.db.exec("ALTER TABLE hidden RENAME TO file_answers");
    }
  });
});

describe("nonsense", () => {
  /** Real field names with values of every kind: that finds more than random letters. */
  const value = fc.oneof(
    fc.jsonValue({ maxDepth: 2 }),
    fc.constantFrom(null, [], {}, [null], [{}], -1, 0.5, 1e308, "", "x", "\u0000", "\ud800"),
  );
  const body = fc.record(
    Object.fromEntries(
      [
        ...["question", "conversation_id", "file_ids", "official", "name", "bytes", "pages"],
        ...["start", "passages", "email", "code"],
      ].map((name) => [name, value]),
    ),
    { requiredKeys: [] },
  );
  const doors = [
    "sign-in/code",
    "sign-in",
    "files",
    "files/*/upload",
    "files/*/passages",
    "files/*/ready",
    "files/*/open",
    "questions",
    "people",
  ];

  test.each(doors)("sent to %s is refused politely, and never breaks the service", async (door) => {
    await fc.assert(
      fc.asyncProperty(body, async (sent) => {
        await app.local.db.exec("DELETE FROM counters");
        const response = await owner.call("POST", door.replace("*", file.id), sent);
        const text = await response.text();
        expect(response.status, `${JSON.stringify(sent)} gave ${text}`).toBeLessThan(500);
      }),
      { numRuns: 40 },
    );
  });

  test("that is far too long is refused before anybody reads it", async () => {
    // Just above the limit. With megabytes, the local server sometimes hangs up while we still send, and that is no answer to test.
    const long = "x".repeat(300_000);
    expect((await app.call("POST", "sign-in/code", { email: long })).status).toBe(413);
    expect((await asha.call("POST", "questions", { question: long })).status).toBe(413);
  });
});
