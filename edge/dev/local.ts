/**
 * Plays the services of the live version on a developer's computer: Neon's database and file storage, the models of
 * Workers AI, and the mail server. So everything runs without an account, and the tests use the same code.
 *
 * Nothing here is used in the live version.
 */

import { mkdir, open, readFile, rm, stat, writeFile } from "node:fs/promises";
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import { dirname, join, resolve } from "node:path";
import { PGlite, type Transaction } from "@electric-sql/pglite";
import { vector } from "@electric-sql/pglite-pgvector";
import { fakeModel, type Model } from "./models.ts";

const SQL_FILE = "../../services/api/src/niryat_api/database/migrations/sql/files.sql";

/** The tables of the Python API that files.sql builds on, as far as we need them. */
const API_TABLES = `
  CREATE TABLE users (id uuid PRIMARY KEY, email varchar(320) UNIQUE NOT NULL, password_hash varchar(200) NOT NULL,
    name varchar(200) NOT NULL, locale varchar(5) NOT NULL, is_active boolean NOT NULL, is_staff boolean NOT NULL,
    created_at timestamptz NOT NULL);
  CREATE TABLE businesses (id uuid PRIMARY KEY, owner_id uuid NOT NULL UNIQUE REFERENCES users (id) ON DELETE CASCADE,
    name varchar(200) NOT NULL, iec varchar(10) NOT NULL, address varchar(400) NOT NULL, state varchar(60) NOT NULL,
    sector varchar(60) NOT NULL);
  CREATE TABLE conversations (id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE);
  CREATE TABLE checkpoints (thread_id text NOT NULL);`;

/** A real PostgreSQL with pgvector, inside this process. Without a folder it lives in memory. */
export async function openDatabase(folder?: string): Promise<PGlite> {
  const db = await PGlite.create({ ...(folder ? { dataDir: folder } : {}), extensions: { vector } });
  const { rows } = await db.query<{ is_new: boolean }>("SELECT to_regclass('files') IS NULL AS is_new");
  if (rows[0]?.is_new) {
    await db.exec(API_TABLES);
    await db.exec(await readFile(join(import.meta.dirname, SQL_FILE), "utf-8"));
  }
  return db;
}

interface Query {
  query: string;
  params: string[];
}

/** Neon sends and receives every value as text. */
const AS_TEXT = new Proxy({}, { get: () => (value: string) => value });

async function runQuery(transaction: Transaction, { query, params }: Query) {
  const result = await transaction.query(query, params, {
    rowMode: "array",
    parsers: AS_TEXT,
    serializers: AS_TEXT,
  });
  return {
    fields: result.fields,
    rows: result.rows,
    rowCount: result.rows.length,
    command: "",
    rowAsArray: true,
  };
}

/** The live version signs in as this role, so the rules for rows count here too. */
function runAll(db: PGlite, queries: Query[]) {
  return db.transaction(async (transaction) => {
    await transaction.exec("SET LOCAL ROLE niryat_edge");
    const results = [];
    for (const query of queries) results.push(await runQuery(transaction, query));
    return results;
  });
}

async function bodyOf(request: IncomingMessage): Promise<Buffer> {
  return Buffer.concat(await Array.fromAsync(request));
}

function sendJson(response: ServerResponse, status: number, body: unknown): void {
  response.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(body));
}

const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET, HEAD, PUT",
  "access-control-allow-headers": "*",
  "access-control-expose-headers": "content-length, content-range, accept-ranges",
};

/** As much of S3 as we use. A changed or missing signature is refused, but the signature itself is not calculated. */
async function storage(request: IncomingMessage, response: ServerResponse, folder: string, url: URL) {
  if (request.method === "OPTIONS") return void response.writeHead(204, CORS).end();
  const path = resolve(join(folder, url.pathname));
  if (!path.startsWith(resolve(folder))) return void response.writeHead(403, CORS).end();
  const isSigned =
    url.searchParams.has("X-Amz-Signature") || request.headers.authorization?.startsWith("AWS4");
  if (!isSigned) return void response.writeHead(403, CORS).end();
  if (request.method === "PUT") {
    const signedHeaders = url.searchParams.get("X-Amz-SignedHeaders") ?? "";
    if (!signedHeaders.split(";").includes("content-length")) return void response.writeHead(403, CORS).end();
    await mkdir(dirname(path), { recursive: true });
    await writeFile(path, await bodyOf(request));
    return void response.writeHead(200, CORS).end();
  }
  if (request.method === "DELETE") {
    await rm(path, { force: true });
    return void response.writeHead(204, CORS).end();
  }
  const size = await stat(path).then(
    (found) => found.size,
    () => null,
  );
  if (size === null) return void response.writeHead(404, CORS).end();
  const range = /^bytes=(\d+)-(\d*)$/.exec(request.headers.range ?? "");
  const from = range ? Number(range[1]) : 0;
  const to = range?.[2] ? Math.min(Number(range[2]), size - 1) : size - 1;
  response.writeHead(range ? 206 : 200, {
    ...CORS,
    "accept-ranges": "bytes",
    "content-type": "application/pdf",
    "content-length": to - from + 1,
    ...(range ? { "content-range": `bytes ${from}-${to}/${size}` } : {}),
  });
  if (request.method === "HEAD") return void response.end();
  const file = await open(path);
  file.createReadStream({ start: from, end: to }).pipe(response);
}

export interface Local {
  url: string;
  db: PGlite;
  /** What the app sent by email, the newest last. */
  mails: { to: string; subject: string; text: string }[];
  close: () => Promise<void>;
}

export interface LocalOptions {
  /** Keeps the data between two starts. Without it everything is gone at the end. */
  folder: string;
  isTemporary?: boolean;
  port?: number;
  model?: Model;
}

export async function startLocal({
  folder,
  isTemporary,
  port = 0,
  model = fakeModel,
}: LocalOptions): Promise<Local> {
  const db = await openDatabase(isTemporary ? undefined : join(folder, "database"));
  const mails: Local["mails"] = [];

  async function answer(request: IncomingMessage, response: ServerResponse): Promise<void> {
    const url = new URL(request.url ?? "/", "http://local");
    if (url.pathname.startsWith("/storage/")) return storage(request, response, folder, url);
    if (url.pathname === "/mail" && request.method === "GET") return sendJson(response, 200, mails);
    const body = JSON.parse((await bodyOf(request)).toString() || "{}");
    if (url.pathname === "/sql") {
      try {
        return sendJson(response, 200, { results: await runAll(db, body.queries) });
      } catch (error) {
        return sendJson(response, 400, { message: (error as Error).message });
      }
    }
    if (url.pathname === "/mail") {
      mails.push(body);
      console.log(`mail to ${body.to}: ${body.subject}`);
      return sendJson(response, 200, {});
    }
    if (url.pathname.startsWith("/ai/")) return model(url.pathname.slice("/ai/".length), body, response);
    response.writeHead(404).end();
  }

  const server: Server = createServer((request, response) => {
    answer(request, response).catch((error) => {
      console.error(error);
      if (!response.headersSent) response.writeHead(500);
      response.end();
    });
  });
  await new Promise<void>((ready) => server.listen(port, "127.0.0.1", ready));
  const address = server.address();
  const usedPort = typeof address === "object" ? address?.port : port;
  return {
    url: `http://127.0.0.1:${usedPort}`,
    db,
    mails,
    async close() {
      server.closeAllConnections();
      await new Promise((closed) => server.close(closed));
      await db.close();
    },
  };
}
