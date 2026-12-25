/** Upload, list, open and delete the PDFs of a person. */

import {
  type FileList,
  LIMITS,
  type NewFile,
  type OwnFile,
  type Passage,
  type UploadTicket,
} from "../../web/src/files/contract.ts";
import {
  allowance,
  correct,
  counters,
  DATABASE_BYTES,
  isTaken,
  OPENED,
  PASSAGE_BYTES,
  PASSAGES,
} from "./budget.ts";
import { type Database, type Statement, sql } from "./db.ts";
import { invalid, limitReached, notFound, text, whole } from "./http.ts";
import { embeddingUnits, type Models, OutOfUnits, tokens } from "./models.ts";
import type { Storage } from "./storage.ts";

const READING_IS_OVER =
  "The free limit for reading new pages is used up for today. The rest can be read after 5:30 in the morning, Indian time.";

/** All files of the person, or one of them. */
function selectFiles(id: string | null = null): Statement {
  return sql`SELECT f.id, f.name, f.bytes, f.pages, f.status, f.created_at, count(p.position) AS passages,
      count(DISTINCT p.page) FILTER (WHERE p.scanned) AS scanned_pages
    FROM files f LEFT JOIN file_passages p ON p.file_id = f.id
    WHERE f.owner_id = me() AND (${id}::uuid IS NULL OR f.id = ${id}::uuid)
    GROUP BY f.id ORDER BY f.created_at DESC`;
}

async function ownFile(db: Database, person: string, id: string): Promise<OwnFile> {
  const file = await db.row<OwnFile>(person, selectFiles(id));
  if (!file) throw notFound("file");
  return file;
}

export async function listFiles(db: Database, person: string): Promise<FileList> {
  const files = await db.rows<OwnFile>(person, selectFiles());
  const used = files.reduce((sum, file) => sum + file.bytes, 0);
  return { files, allowance: await allowance(db, person, used) };
}

export async function createFile(
  db: Database,
  storage: Storage,
  person: string,
  body: Partial<NewFile>,
): Promise<UploadTicket> {
  const name = storable(text(body.name, "name of the file", 200));
  const bytes = whole(body.bytes, "size of the file", 1, LIMITS.bytes);
  const pages = whole(body.pages, "number of pages", 1, LIMITS.pages);
  // One person's requests wait for each other here, so two at once cannot both take the last place.
  const [[database], , [row]] = (await db.all(
    person,
    // The size on the disk does not shrink when files are deleted, although their space is used again. So the living rows count,
    // as soon as PostgreSQL knows how many they are.
    sql`SELECT least(pg_database_size(current_database()), CASE WHEN reltuples > 0 THEN reltuples * ${PASSAGE_BYTES}::int END) AS bytes
      FROM pg_class WHERE oid = 'file_passages'::regclass`,
    sql`SELECT pg_advisory_xact_lock(hashtextextended(me()::text, 0))`,
    sql`INSERT INTO files (owner_id, name, bytes, pages) SELECT me(), ${name}, ${bytes}, ${pages}
      FROM (SELECT count(*) AS files, coalesce(sum(bytes), 0) AS bytes FROM files WHERE owner_id = me()) AS used
      WHERE used.files < ${LIMITS.files}::int AND used.bytes + ${bytes}::bigint <= ${LIMITS.bytesOfAll}::bigint
        AND (SELECT count(*) FROM file_passages WHERE owner_id = me()) < ${PASSAGES}::int
      RETURNING id`,
  )) as [[{ bytes: number }], unknown, [{ id: string }?]];
  if (!row)
    throw limitReached("There is no room for this file. Please delete a file that you no longer need.");
  if (database.bytes > DATABASE_BYTES) {
    await db.all(person, sql`DELETE FROM files WHERE id = ${row.id}::uuid AND owner_id = me()`);
    throw limitReached("The free space of the app is full, so it cannot take new files at the moment.");
  }
  const file = await ownFile(db, person, row.id);
  return { file, upload_url: await storage.uploadUrl(person, file.id, bytes) };
}

/** PostgreSQL has no zero character and no half of a pair in its texts, and some PDFs do. */
const storable = (value: string) => value.replaceAll("\u0000", "").toWellFormed();

function checkedPassage(passage: Partial<Passage>, pages: number) {
  const boxes = Array.isArray(passage.boxes) ? passage.boxes.slice(0, 8) : [];
  if (!boxes.every((box) => Array.isArray(box) && box.length === 4 && box.every(Number.isFinite))) {
    throw invalid("The places on the page are not readable.");
  }
  return {
    page: whole(passage.page, "page", 1, pages),
    heading: storable(String(passage.heading ?? "").slice(0, 200)),
    text: storable(text(passage.text, "text", LIMITS.passageLength)),
    boxes,
    scanned: passage.scanned === true,
  };
}

/** Takes the next passages of a file. Sending the same ones again changes nothing, so the browser may repeat. */
export async function addPassages(
  db: Database,
  models: Models,
  person: string,
  id: string,
  body: Partial<{ start: number; passages: Partial<Passage>[] }>,
): Promise<{ passages: number }> {
  const file = await ownFile(db, person, id);
  const start = whole(body.start, "first passage", 0, file.passages);
  const list = Array.isArray(body.passages) ? body.passages : [];
  if (list.length < 1 || list.length > LIMITS.batch) throw invalid(`Send 1 to ${LIMITS.batch} passages.`);
  const passages = list.map((passage) => checkedPassage(passage, file.pages));

  const units = embeddingUnits(
    tokens(passages.reduce((sum, { text, heading }) => sum + text.length + heading.length, 0)),
  );
  if (!(await isTaken(db, counters.reading(), units))) throw limitReached(READING_IS_OVER);
  let vectors: string[];
  try {
    vectors = await models.embedPassages(passages.map(({ heading, text }) => ({ title: heading, text })));
  } catch (error) {
    await db.all(null, correct(counters.reading(), -units));
    throw error instanceof OutOfUnits ? limitReached(READING_IS_OVER) : error;
  }
  const rows = passages.map((passage, index) => ({
    ...passage,
    position: start + index,
    meaning: vectors[index],
  }));
  await db.all(
    person,
    sql`INSERT INTO file_passages (file_id, position, owner_id, page, heading, text, boxes, scanned, meaning)
      SELECT f.id, p.position, f.owner_id, p.page, p.heading, p.text, p.boxes, p.scanned, p.meaning::halfvec
      FROM files f, jsonb_to_recordset(${JSON.stringify(rows)}::jsonb)
        AS p (position int, page int, heading text, text text, boxes jsonb, scanned boolean, meaning text)
      WHERE f.id = ${id}::uuid AND f.owner_id = me() AND f.status = 'reading'
      ON CONFLICT (file_id, position) DO NOTHING`,
  );
  return { passages: Math.max(file.passages, start + passages.length) };
}

/** The file counts as read when the PDF and all of its passages are there. */
export async function finishFile(
  db: Database,
  storage: Storage,
  person: string,
  id: string,
  body: Partial<{ passages: number }>,
): Promise<OwnFile> {
  const file = await ownFile(db, person, id);
  if (file.passages === 0) {
    throw invalid("There is no text in this PDF, not even in its pictures. So it cannot be searched.");
  }
  if (file.passages !== body.passages) throw invalid("Some passages are missing. Please try again.");
  if ((await storage.size(person, id)) !== file.bytes) {
    throw invalid("The PDF did not arrive completely. Please try again.");
  }
  await db.all(person, sql`UPDATE files SET status = 'ready' WHERE id = ${id}::uuid AND owner_id = me()`);
  return { ...file, status: "ready" };
}

/** A fresh address for the upload, if the first one got too old or the connection broke. */
export async function uploadAgain(db: Database, storage: Storage, person: string, id: string) {
  const file = await ownFile(db, person, id);
  const isThere = (await storage.size(person, id)) === file.bytes;
  return { file, upload_url: isThere ? "" : await storage.uploadUrl(person, id, file.bytes) };
}

export async function openFile(db: Database, storage: Storage, person: string, id: string) {
  const file = await ownFile(db, person, id);
  if (!(await isTaken(db, counters.traffic(), Math.min(file.bytes, OPENED)))) {
    throw limitReached(
      "PDFs cannot be opened until the first day of next month, because the free traffic is used up. Questions still work.",
    );
  }
  return { file, url: await storage.readUrl(person, id) };
}

export async function deleteFile(db: Database, storage: Storage, person: string, id: string): Promise<void> {
  await ownFile(db, person, id);
  // The PDF goes first. If that fails, the file is still in the list, and the person can try again.
  await storage.remove(person, id);
  await db.all(person, sql`DELETE FROM files WHERE id = ${id}::uuid AND owner_id = me()`);
}

/** Deletes at most this many PDFs in a night, because a call may ask other services only 50 times. */
const SWEPT = 30;

/**
 * Deletes PDFs that belong to no file any more: of removed people, of deleted files, and of uploads that nobody finished. New
 * ones stay for a day, because their upload may still be running.
 */
export async function sweep(db: Database, storage: Storage): Promise<void> {
  await db.all(null, sql`SELECT forget_old_uploads()`);
  const yesterday = Date.now() - 86_400_000;
  const stored = (await storage.list()).filter(({ changed }) => changed < yesterday);
  const known = await db.rows<{ id: string }>(
    null,
    sql`SELECT id FROM known_files(${stored.map(({ file }) => file)}::uuid[])`,
  );
  // Nothing known at all looks like a new or a wrong database, and not like a hundred files to delete.
  if (known.length === 0) return;
  const ids = new Set(known.map(({ id }) => id));
  const lost = stored.filter(({ file }) => !ids.has(file)).slice(0, SWEPT);
  for (const { owner, file } of lost) await storage.remove(owner, file);
}
