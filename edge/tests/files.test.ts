import { afterAll, beforeAll, beforeEach, describe, expect, test } from "vitest";
import type { FileList, OwnFile, UploadTicket } from "../../web/src/files/contract.ts";
import { type App, ask, type Guest, ok, PDF, passage, refusal, startApp, upload } from "./app.ts";

let app: App;
let asha: Guest;
let ravi: Guest;

beforeAll(async () => {
  app = await startApp();
}, 60_000);
afterAll(() => app.close());

beforeEach(async () => {
  await app.local.db.exec("DELETE FROM users; DELETE FROM counters;");
  asha = await app.join("Asha");
  ravi = await app.join("Ravi");
});

const LAW = [
  passage(3, "The exporter shall keep the records for at least three years.", { heading: "Article 3.22" }),
  passage(4, "Toys need a CE mark before they are sold in the Union."),
];
const list = async (guest: Guest) => ok<FileList>(guest.call("GET", "files"));

describe("a file", () => {
  test("is announced, sent, read and then in the list", async () => {
    const file = await upload(asha, "Law.pdf", LAW);
    const { files, allowance } = await list(asha);
    expect(files).toEqual([file]);
    expect(file).toMatchObject({
      name: "Law.pdf",
      pages: 20,
      passages: 2,
      scanned_pages: 0,
      status: "ready",
    });
    expect(allowance).toMatchObject({
      bytes_used: PDF.length,
      questions: 20,
      questions_left: 20,
      can_open: true,
    });
  });

  test("opens for its owner with an address that is signed", async () => {
    const { id } = await upload(asha, "Law.pdf", LAW);
    const { url } = await ok<{ url: string }>(asha.call("POST", `files/${id}/open`));
    const part = await fetch(url, { headers: { range: "bytes=0-7" } });
    expect([part.status, await part.text()]).toEqual([206, "%PDF-1.7"]);
    expect((await fetch(url.split("?")[0] ?? "")).status).toBe(403);
  });

  test("goes with its PDF, its passages and its quotes", async () => {
    const { id } = await upload(asha, "Law.pdf", LAW);
    const { answer } = await ask(asha, "How long do I keep the records?");
    expect(answer.sources).toHaveLength(1);
    const { url } = await ok<{ url: string }>(asha.call("POST", `files/${id}/open`));

    await ok(asha.call("DELETE", `files/${id}`));
    expect((await fetch(url)).status).toBe(404);
    expect((await list(asha)).files).toEqual([]);
    const left = await app.local.db.query("SELECT sources FROM file_answers");
    expect(left.rows).toEqual([{ sources: [] }]);
    expect((await app.local.db.query("SELECT FROM file_passages")).rows).toHaveLength(0);
  });

  test("can go on after an interruption, and repeated passages count once", async () => {
    const announced = await ok<UploadTicket>(
      asha.call("POST", "files", { name: "Law.pdf", bytes: PDF.length, pages: 9 }),
    );
    const path = `files/${announced.file.id}`;
    await ok(asha.call("POST", `${path}/passages`, { start: 0, passages: LAW.slice(0, 1) }));
    await ok(asha.call("POST", `${path}/passages`, { start: 0, passages: LAW.slice(0, 1) }));

    const again = await ok<UploadTicket>(asha.call("POST", `${path}/upload`));
    expect(again.file).toMatchObject({ status: "reading", passages: 1 });
    await fetch(again.upload_url, { method: "PUT", body: PDF });
    expect(await ok<UploadTicket>(asha.call("POST", `${path}/upload`))).toMatchObject({ upload_url: "" });

    await ok(asha.call("POST", `${path}/passages`, { start: 1, passages: LAW.slice(1) }));
    expect(await ok<OwnFile>(asha.call("POST", `${path}/ready`, { passages: 2 }))).toMatchObject({
      status: "ready",
    });
  });

  test("is not ready while something is missing", async () => {
    const { file } = await ok<UploadTicket>(
      asha.call("POST", "files", { name: "A.pdf", bytes: PDF.length, pages: 9 }),
    );
    const finish = (passages: number) => refusal(asha.call("POST", `files/${file.id}/ready`, { passages }));
    expect(await finish(0)).toEqual([422, expect.stringContaining("no text in this PDF")]);
    await ok(asha.call("POST", `files/${file.id}/passages`, { start: 0, passages: LAW }));
    expect(await finish(5)).toEqual([422, expect.stringContaining("passages are missing")]);
    expect(await finish(2)).toEqual([422, expect.stringContaining("did not arrive")]);
    expect((await ask(asha, "How long do I keep the records?")).answer.outcome).toBe("not_found");
  });

  test.each([
    ["a size above the limit", { name: "A.pdf", bytes: 60 * 1024 * 1024, pages: 5 }],
    ["too many pages", { name: "A.pdf", bytes: 5, pages: 1501 }],
    ["no name", { name: " ", bytes: 5, pages: 5 }],
    ["a size that is no number", { name: "A.pdf", bytes: "5", pages: 5 }],
  ])("is refused with %s", async (_, body) => {
    expect((await asha.call("POST", "files", body)).status).toBe(422);
  });

  test.each([
    ["a page that does not exist", { start: 0, passages: [passage(21, "x")] }],
    ["a gap", { start: 5, passages: [passage(1, "x")] }],
    ["too many at once", { start: 0, passages: Array.from({ length: 13 }, () => passage(1, "x")) }],
    ["a text that is too long", { start: 0, passages: [passage(1, "x".repeat(1601))] }],
    ["a place that is no number", { start: 0, passages: [{ ...passage(1, "x"), boxes: [[0, 0, 1, "1"]] }] }],
  ])("passages are refused with %s", async (_, body) => {
    const { file } = await ok<UploadTicket>(
      asha.call("POST", "files", { name: "A.pdf", bytes: 5, pages: 20 }),
    );
    expect((await asha.call("POST", `files/${file.id}/passages`, body)).status).toBe(422);
  });
});

describe("the limits", () => {
  const announce = (guest: Guest) => guest.call("POST", "files", { name: "A.pdf", bytes: 5, pages: 5 });

  test("40 files for each person", async () => {
    const add =
      "INSERT INTO files (owner_id, name, bytes, pages) SELECT $1, 'x', 1, 1 FROM generate_series(1, 40)";
    await app.local.db.query(add, [asha.id]);
    expect(await refusal(announce(asha))).toEqual([429, expect.stringContaining("no room")]);
    expect((await announce(ravi)).status).toBe(201);
  });

  test("400 MB for each person", async () => {
    await app.local.db.query(
      "INSERT INTO files (owner_id, name, bytes, pages) VALUES ($1, 'x', 419430400, 1)",
      [asha.id],
    );
    expect((await announce(asha)).status).toBe(429);
  });

  test("traffic of the month: PDFs stay closed, questions still work", async () => {
    const { id } = await upload(asha, "Law.pdf", LAW);
    await app.local.db.exec(
      "INSERT INTO counters VALUES ('traffic', date_trunc('month', now(), 'UTC'), 3999999999)",
    );
    expect(await refusal(asha.call("POST", `files/${id}/open`))).toEqual([
      429,
      expect.stringContaining("next month"),
    ]);
    expect((await list(asha)).allowance.can_open).toBe(false);
    expect((await ask(asha, "How long do I keep the records?")).answer.outcome).toBe("answered");
  });

  test("pages of the day: the upload can go on tomorrow", async () => {
    await app.local.db.exec(
      "INSERT INTO counters VALUES ('units:reading', date_trunc('day', now(), 'UTC'), 1000)",
    );
    const { file } = await ok<UploadTicket>(announce(asha));
    const send = () => asha.call("POST", `files/${file.id}/passages`, { start: 0, passages: LAW });
    expect((await announce(asha)).status).toBe(201);
    expect(await refusal(send())).toEqual([429, expect.stringContaining("5:30")]);
    await app.local.db.exec("UPDATE counters SET since = since - interval '1 day'");
    expect(
      (await asha.call("POST", `files/${file.id}/passages`, { start: 0, passages: [passage(1, "x")] }))
        .status,
    ).toBe(200);
  });
});

describe("another person", () => {
  test("cannot see, open, change or delete a file", async () => {
    const { id } = await upload(asha, "Secret.pdf", LAW);
    expect((await list(ravi)).files).toEqual([]);
    const tries = [
      ravi.call("POST", `files/${id}/open`),
      ravi.call("POST", `files/${id}/upload`),
      ravi.call("POST", `files/${id}/passages`, { start: 0, passages: LAW }),
      ravi.call("POST", `files/${id}/ready`, { passages: 2 }),
      ravi.call("DELETE", `files/${id}`),
    ];
    expect((await Promise.all(tries)).map(({ status }) => status)).toEqual([404, 404, 404, 404, 404]);
    expect((await list(asha)).files).toHaveLength(1);
  });

  test("gets no answer from it, not even by its id", async () => {
    const { id } = await upload(asha, "Secret.pdf", LAW);
    const { answer } = await ask(ravi, "How long do I keep the records?", { file_ids: [id] });
    expect(answer).toMatchObject({ outcome: "not_found", sources: [] });
  });

  test("is stopped by the database itself, even if a query forgets the owner", async () => {
    const { id } = await upload(asha, "Secret.pdf", LAW);
    await ask(asha, "How long do I keep the records?");
    const seen = await app.local.db.transaction(async (transaction) => {
      await transaction.exec("SET LOCAL ROLE niryat_edge");
      await transaction.query("SELECT set_config('niryat.user', $1, true)", [ravi.id]);
      const count = async (table: string) => (await transaction.query(`SELECT FROM ${table}`)).rows.length;
      const changed = await transaction.query("UPDATE files SET name = 'mine'");
      return [
        await count("files"),
        await count("file_passages"),
        await count("file_answers"),
        // This function runs with the rights of the owner of the tables.
        await count(`search_words('records', ARRAY['${id}']::uuid[], 9)`),
        changed.affectedRows,
      ];
    });
    expect(seen).toEqual([0, 0, 0, 0, 0]);
  });

  test("can search the words of their own file", async () => {
    const { id } = await upload(ravi, "Own.pdf", LAW);
    const found = await app.local.db.transaction(async (transaction) => {
      await transaction.exec("SET LOCAL ROLE niryat_edge");
      await transaction.query("SELECT set_config('niryat.user', $1, true)", [ravi.id]);
      return transaction.query("SELECT * FROM search_words('records', ARRAY[$1::uuid], 9)", [id]);
    });
    expect(found.rows.length).toBeGreaterThan(0);
  });

  test("cannot put a file into somebody else's account", async () => {
    const insert = app.local.db.transaction(async (transaction) => {
      await transaction.exec("SET LOCAL ROLE niryat_edge");
      await transaction.query("SELECT set_config('niryat.user', $1, true)", [ravi.id]);
      await transaction.query("INSERT INTO files (owner_id, name, bytes, pages) VALUES ($1, 'x', 1, 1)", [
        asha.id,
      ]);
    });
    await expect(insert).rejects.toThrow("row-level security");
  });
});

test("the night job removes old uploads and PDFs that belong to nobody", async () => {
  await upload(asha, "Law.pdf", LAW);
  await upload(ravi, "Deleted.pdf", LAW);
  await ok(asha.call("POST", "files", { name: "Old.pdf", bytes: 5, pages: 5 }));
  await ok(asha.call("POST", "files", { name: "New.pdf", bytes: 5, pages: 5 }));
  await app.local.db.exec(`UPDATE files SET created_at = now() - interval '8 days' WHERE name IN ('Old.pdf', 'Law.pdf');
    DELETE FROM files WHERE name = 'Deleted.pdf'`);
  const night = () => app.worker.getWorker().scheduled({ cron: "5 0 * * *" });
  await night();
  expect((await list(asha)).files.map(({ name }) => name).sort()).toEqual(["Law.pdf", "New.pdf"]);
  expect(await app.stored(ravi), "a new PDF may still be on its way").toHaveLength(1);
  await app.age();
  await night();
  expect(await app.stored(ravi)).toHaveLength(0);
  expect(await app.stored(asha)).toHaveLength(1);
});

test("the night job deletes no PDF when the database knows none of them", async () => {
  await upload(asha, "Law.pdf", LAW);
  await app.age();
  await app.local.db.exec("DELETE FROM files");
  await app.worker.getWorker().scheduled({ cron: "5 0 * * *" });
  expect(await app.stored(asha)).toHaveLength(1);
});

test("signs that PostgreSQL cannot store do not stop an upload", async () => {
  const strange = { ...passage(1, `Rule \ud800 \u0000 one`), heading: `${"a".repeat(199)}😀 \u0000` };
  expect(await upload(asha, "Strange.pdf", [strange])).toMatchObject({ status: "ready" });
});

test("many announcements at once cannot pass the limit", async () => {
  const file = (name: number) => ({ name: `${name}.pdf`, bytes: 50e6, pages: 1 });
  const answers = await Promise.all(
    Array.from({ length: 14 }, (_, name) => asha.call("POST", "files", file(name))),
  );
  expect(answers.filter(({ status }) => status === 200 || status === 201)).toHaveLength(8);
});
