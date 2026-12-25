import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { afterAll, beforeAll, beforeEach, describe, expect, test } from "vitest";
import type { Person } from "../../web/src/files/contract.ts";
import { storage_fails } from "../dev/local.ts";
import { fakeModel, scriptedModel } from "../dev/models.ts";
import type { Database } from "../src/db.ts";
import type { Env } from "../src/env.ts";
import { sendInvitation } from "../src/people.ts";
import { type App, ask, type Guest, ok, passage, refusal, startApp, upload } from "./app.ts";

let app: App;
let owner: Guest;
let render: Server;
/** What arrived at the Python API. */
let seen: { url?: string; key?: unknown; cookie?: unknown; from?: unknown }[] = [];
let render_answers = { status: 200, type: "application/json" };

beforeAll(async () => {
  render = createServer((request, response) => {
    const { "x-niryat-edge": key, "x-forwarded-for": from, cookie } = request.headers;
    seen.push({ url: request.url, key, cookie, from });
    response
      .writeHead(render_answers.status, { "content-type": render_answers.type })
      .end('{"from":"python"}');
  });
  await new Promise<void>((ready) => render.listen(0, "127.0.0.1", ready));
  const url = `http://127.0.0.1:${(render.address() as AddressInfo).port}`;
  app = await startApp({ API_URL: url, ENGINE_URL: url });
}, 60_000);
afterAll(async () => {
  render.closeAllConnections();
  render.close();
  await app.close();
});

beforeEach(async () => {
  await app.local.db.exec("DELETE FROM users; DELETE FROM counters; DELETE FROM sign_in_codes;");
  app.local.mails.length = 0;
  seen = [];
  render_answers = { status: 200, type: "application/json" };
  owner = await app.join("Owner", true);
});

const askForCode = (email: string) => app.call("POST", "sign-in/code", { email });
const enter = (email: string, code: string) => app.call("POST", "sign-in", { email, code });

async function code(): Promise<string> {
  for (let tries = 0; tries < 50; tries += 1) {
    const mail = app.local.mails.at(-1);
    if (mail) return mail.subject.slice(0, 6);
    await new Promise((later) => setTimeout(later, 20));
  }
  throw new Error("No mail came.");
}

describe("signing in", () => {
  test("works with the code from the email, once", async () => {
    await ok(askForCode(" Owner@Example.com "));
    const sent = await code();
    const response = await enter("owner@example.com", sent);
    const cookie = response.headers.get("set-cookie") ?? "";
    expect(cookie).toMatch(/^niryat_session=[\w.-]+; Path=\/; HttpOnly; SameSite=Lax; Max-Age=1209600$/);
    const me = await ok(app.call("GET", "auth/me", undefined, { cookie: cookie.split(";")[0] ?? "" }));
    expect(me).toEqual({
      id: owner.id,
      email: "owner@example.com",
      name: "Owner",
      is_staff: true,
      is_guest: false,
      locale: "en",
      business: null,
    });
    expect((await enter("owner@example.com", sent)).status).toBe(401);
  });

  test("says nothing about addresses that are not invited", async () => {
    expect((await askForCode("stranger@example.com")).status).toBe(204);
    await new Promise((later) => setTimeout(later, 200));
    expect(app.local.mails).toEqual([]);
  });

  test("a code is worthless after five wrong tries", async () => {
    await ok(askForCode("owner@example.com"));
    const sent = await code();
    const wrong = sent === "000000" ? "111111" : "000000";
    for (let round = 0; round < 5; round += 1)
      expect((await enter("owner@example.com", wrong)).status).toBe(401);
    await app.local.db.exec("DELETE FROM counters"); // so that only the code itself counts
    expect((await enter("owner@example.com", sent)).status).toBe(401);
  });

  test("a code is worthless after ten minutes", async () => {
    await ok(askForCode("owner@example.com"));
    const sent = await code();
    await app.local.db.exec("UPDATE sign_in_codes SET expires_at = expires_at - interval '10 minutes'");
    expect((await enter("owner@example.com", sent)).status).toBe(401);
  });

  test("too many attempts have to wait", async () => {
    for (let round = 0; round < 5; round += 1) await ok(askForCode("owner@example.com"));
    expect(await refusal(askForCode("owner@example.com"))).toEqual([
      429,
      expect.stringContaining("15 minutes"),
    ]);
  });

  test("an address cannot carry commands for the mail server", async () => {
    expect((await askForCode("a@b.com>\r\nRCPT TO:<c@d.com")).status).toBe(422);
  });

  test.each([
    ["none", ""],
    ["a changed one", "niryat_session=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ4In0.AAAA"],
    ["one without a signature", "niryat_session=eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4In0."],
  ])("a session is needed, and %s does not count", async (_, cookie) => {
    expect((await app.call("GET", "files", undefined, { cookie })).status).toBe(401);
  });
});

describe("people", () => {
  test("are invited and removed by the owner, with everything they had", async () => {
    const asha = await ok<Person>(owner.call("POST", "people", { email: "Asha@Example.com", name: "Asha" }));
    expect(asha).toMatchObject({ email: "asha@example.com", is_staff: false });
    expect(await ok<Person[]>(owner.call("GET", "people"))).toHaveLength(2);

    const guest = await app.join("Ravi");
    await upload(guest, "Law.pdf", [passage(1, "Keep the records for three years.")]);
    await ask(guest, "How long do I keep the records?");
    await app.local.db.query("INSERT INTO conversations VALUES (gen_random_uuid(), $1)", [guest.id]);
    await app.local.db.exec(
      "INSERT INTO checkpoints SELECT id FROM conversations; INSERT INTO checkpoints VALUES ('x')",
    );

    await ok(owner.call("DELETE", `people/${guest.id}`));
    const tables = ["files", "file_passages", "file_answers", "conversations"];
    for (const table of tables) {
      expect((await app.local.db.query(`SELECT FROM ${table}`)).rows, table).toHaveLength(0);
    }
    expect((await app.local.db.query("SELECT * FROM checkpoints")).rows).toEqual([{ thread_id: "x" }]);
    expect((await guest.call("GET", "files")).status).toBe(401);
  });

  test("are removed even if one answer quotes several of their files", async () => {
    const guest = await app.join("Ravi");
    await upload(guest, "Law.pdf", [passage(1, "Keep the records for three years.")]);
    await upload(guest, "Guide.pdf", [passage(1, "Keep the records in a dry room.")]);
    app.model.current = scriptedModel(() => "Keep the records for three years [1] in a dry room [2].");
    const { answer } = await ask(guest, "How do I keep the records?");
    app.model.current = fakeModel;
    expect(new Set(answer.sources.map((source) => source.file_id)).size).toBe(2);
    await ok(guest.call("DELETE", "auth/me"));
    expect((await app.local.db.query("SELECT FROM file_answers")).rows).toHaveLength(0);
    expect((await guest.call("GET", "files")).status).toBe(401);
  });

  test("get an email that says how to sign in, and again if it got lost", async () => {
    const asha = await ok<Person>(owner.call("POST", "people", { email: "asha@example.com", name: "Asha" }));
    await ok(owner.call("POST", `people/${asha.id}/invitation`));
    await ok(owner.call("POST", `people/${asha.id}/invitation`));
    expect(app.local.mails).toHaveLength(2);
    const [mail] = app.local.mails;
    expect(mail).toMatchObject({ to: "asha@example.com", subject: "Owner invites you to NiryatPath" });
    expect(mail?.text).toMatch(/^1\. Open https?:\/\/[^/\s]+$/m);

    const ravi = await app.join("Ravi");
    expect((await ravi.call("POST", `people/${asha.id}/invitation`)).status).toBe(403);
    expect((await owner.call("POST", `people/${crypto.randomUUID()}/invitation`)).status).toBe(404);
    expect(app.local.mails).toHaveLength(2);
  });

  test("the operator learns that an email could not be sent", async () => {
    const operator = { id: "1", email: "owner@example.com", name: "Owner", is_staff: true };
    const db = { row: async () => ({ email: "asha@example.com", name: "Asha" }) } as unknown as Database;
    const work = sendInvitation({} as Env, db, operator, "2", "https://app.example"); // no mail account is set
    await expect(work).rejects.toMatchObject({ status: 502, message: expect.stringContaining("Asha") });
  });

  test("can remove themselves, and nobody else", async () => {
    const [asha, ravi] = [await app.join("Asha"), await app.join("Ravi")];
    expect((await asha.call("DELETE", `people/${ravi.id}`)).status).toBe(403);
    expect((await asha.call("GET", "people")).status).toBe(403);
    expect((await asha.call("POST", "people", { email: "x@y.in", name: "X" })).status).toBe(403);
    expect((await asha.call("DELETE", "auth/me")).status).toBe(204);
    expect((await asha.call("GET", "auth/me")).status).toBe(401);
    expect((await ravi.call("GET", "auth/me")).status).toBe(200);
  });

  test("lose their access at once, even if the storage does not work", async () => {
    const guest = await app.join("Ravi");
    await upload(guest, "Law.pdf", [passage(1, "Keep the records for three years.")]);
    storage_fails.now = true;
    await ok(owner.call("DELETE", `people/${guest.id}`));
    storage_fails.now = false;
    expect((await guest.call("GET", "files")).status).toBe(401);
  });

  test("cannot leave the app without an operator", async () => {
    expect(await refusal(owner.call("DELETE", "auth/me"))).toEqual([
      409,
      expect.stringContaining("only operator"),
    ]);
  });

  test("cannot be invited twice, and not more than twelve", async () => {
    const invite = (name: string) => owner.call("POST", "people", { email: `${name}@example.com`, name });
    expect((await invite("owner")).status).toBe(409);
    for (let number = 1; number < 12; number += 1) await ok(invite(`p${number}`));
    expect(await refusal(invite("p12"))).toEqual([429, expect.stringContaining("12 people")]);
  });
});

describe("the tools on Render", () => {
  test("get the request with the key and the session", async () => {
    expect(await ok(owner.call("GET", "products/search?q=shoes"))).toEqual({ from: "python" });
    expect(seen).toEqual([
      {
        url: "/api/v1/products/search?q=shoes",
        key: "local-edge-key",
        cookie: expect.stringContaining("niryat_session="),
        from: expect.any(String),
      },
    ]);
  });

  test("are closed for people who have not signed in", async () => {
    expect((await app.call("GET", "products/search?q=shoes")).status).toBe(401);
    expect(seen).toEqual([]);
  });

  test("do not open a second door to the accounts", async () => {
    for (const path of ["auth/register", "auth/guest", "auth/login", "auth%2Fguest", "%61uth/guest"]) {
      expect((await owner.call("POST", path, {})).status, path).toBe(404);
    }
    expect((await owner.call("PUT", "auth/me/business", { name: "Shop" })).status).toBe(200);
    expect(seen).toHaveLength(1);
  });

  test("say that they are starting, when Render answers for them", async () => {
    render_answers = { status: 503, type: "text/html" };
    expect(await refusal(owner.call("GET", "countries"))).toEqual([503, expect.stringContaining("starting")]);
    expect(await ok(owner.call("GET", "tools"))).toEqual({ ready: false });
    render_answers = { status: 200, type: "application/json" };
    expect(await ok(owner.call("GET", "tools"))).toEqual({ ready: true });
  });

  test("pass on their own errors", async () => {
    render_answers = { status: 500, type: "application/problem+json" };
    expect((await owner.call("GET", "countries")).status).toBe(500);
  });
});
