/**
 * Plays the services of the live version on a developer's computer: Neon's database and file storage, the models of
 * Workers AI, and the mail server. So everything runs without an account, and the tests use the same code.
 *
 * Nothing here is used in the live version.
 */

import { mkdir, open, readdir, readFile, rm, stat, writeFile } from "node:fs/promises";
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import { dirname, join, resolve } from "node:path";
import { PGlite } from "@electric-sql/pglite";
import { vector } from "@electric-sql/pglite-pgvector";
import { Pool } from "pg";
import { fakeModel, type Model } from "./models.ts";
import { usageAnswer } from "./usage.ts";

const SQL = "../../services/api/src/niryat_api/database/migrations/sql";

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
    for (const file of ["files.sql", "night.sql", "forget.sql", "choice.sql"]) {
      await db.exec(await readFile(join(import.meta.dirname, SQL, file), "utf-8"));
    }
  }
  return db;
}

interface Query {
  query: string;
  params: string[];
}

/** Neon sends and receives every value as text. */
const AS_TEXT = new Proxy({}, { get: () => (value: string) => value });

/** The live version signs in as this role, so the rules for rows count here too. */
const AS_EDGE = "SET LOCAL ROLE niryat_edge";

/** Runs queries in one transaction. */
type Run = (queries: Query[]) => Promise<unknown[]>;

function answerOf({ fields, rows }: { fields: unknown[]; rows: unknown[] }) {
  return { fields, rows, rowCount: rows.length, command: "", rowAsArray: true };
}

function runInside(db: PGlite): Run {
  const options = { rowMode: "array", parsers: AS_TEXT, serializers: AS_TEXT } as const;
  return (queries) =>
    db.transaction(async (transaction) => {
      await transaction.exec(AS_EDGE);
      const results = [];
      for (const { query, params } of queries) {
        results.push(answerOf(await transaction.query(query, params, options)));
      }
      return results;
    });
}

/** The same on a PostgreSQL server, which the Python API can use at the same time. */
function runOnServer(pool: Pool): Run {
  const types = { getTypeParser: () => (value: string) => value };
  return async (queries) => {
    const client = await pool.connect();
    try {
      await client.query(`BEGIN; ${AS_EDGE}`);
      const results = [];
      for (const { query, params } of queries) {
        results.push(answerOf(await client.query({ text: query, values: params, rowMode: "array", types })));
      }
      await client.query("COMMIT");
      return results;
    } catch (error) {
      await client.query("ROLLBACK");
      throw error;
    } finally {
      client.release();
    }
  };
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
  // Not more: the live storage does not tell the browser that it knows parts of files.
  "access-control-expose-headers": "etag",
};

/** For tests: the storage answers every request with an error. */
export const storage_fails = { now: false };

/** Files whose size somebody has asked for. */
const askedSizes = new Set<string>();

async function listStored(response: ServerResponse, bucket: string): Promise<void> {
  const names = await readdir(bucket, { recursive: true }).catch(() => []);
  const entries = names
    .filter((name) => name.endsWith(".pdf"))
    .map(async (name) => {
      const { mtime, size } = await stat(join(bucket, name));
      return `<Contents><Key>${name.replaceAll("\\", "/")}</Key><LastModified>${mtime.toISOString()}</LastModified><Size>${size}</Size></Contents>`;
    });
  response.end(`<ListBucketResult>${(await Promise.all(entries)).join("")}</ListBucketResult>`);
}

/** As much of S3 as we use. A changed or missing signature is refused, but the signature itself is not calculated. */
async function storage(request: IncomingMessage, response: ServerResponse, folder: string, url: URL) {
  if (request.method === "OPTIONS") return void response.writeHead(204, CORS).end();
  if (storage_fails.now) return void response.writeHead(503, CORS).end();
  if (url.searchParams.get("list-type") === "2")
    return listStored(response, resolve(join(folder, url.pathname)));
  const path = resolve(join(folder, url.pathname));
  if (!path.startsWith(resolve(folder))) return void response.writeHead(403, CORS).end();
  const isSigned =
    url.searchParams.has("X-Amz-Signature") || request.headers.authorization?.startsWith("AWS4");
  if (!isSigned) return void response.writeHead(403, CORS).end();
  // So it is in the live version: Cloudflare's cache turns the first HEAD for a new PDF into a GET, and then the signature is wrong.
  if (request.method === "HEAD" && !askedSizes.has(path)) {
    askedSizes.add(path);
    return void response.writeHead(403, CORS).end();
  }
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

export interface Services {
  url: string;
  /** What the app sent by email, the newest last. */
  mails: { to: string; subject: string; text: string }[];
  /** Runs a statement with all rights. */
  execute: (statement: string) => Promise<unknown>;
  close: () => Promise<void>;
}

interface Options {
  /** For the PDFs, and for the database if it is not temporary. */
  folder: string;
  port?: number;
  model?: Model;
}

export interface Local extends Services {
  db: PGlite;
}

/** With a database of its own. A temporary one lives in memory and is gone at the end. */
export async function startLocal({
  isTemporary,
  ...options
}: Options & { isTemporary?: boolean }): Promise<Local> {
  const db = await openDatabase(isTemporary ? undefined : join(options.folder, "database"));
  const services = await startServices(runInside(db), options);
  return {
    ...services,
    db,
    execute: (statement) => db.exec(statement),
    close: () => services.close().then(() => db.close()),
  };
}

/** With the database of the Python API, which has to create its tables first: "niryat prepare". */
export async function startOnServer(address: string, options: Options): Promise<Services> {
  const db = new Pool({ connectionString: address, max: 8 });
  const services = await startServices(runOnServer(db), options);
  return {
    ...services,
    execute: (statement) => db.query(statement),
    close: () => services.close().then(() => db.end()),
  };
}

async function startServices(
  run: Run,
  { folder, port = 0, model = fakeModel }: Options,
): Promise<Omit<Services, "execute">> {
  const mails: Services["mails"] = [];

  async function answer(request: IncomingMessage, response: ServerResponse): Promise<void> {
    const url = new URL(request.url ?? "/", "http://local");
    if (url.pathname.startsWith("/storage/")) return storage(request, response, folder, url);
    if (url.pathname === "/mail" && request.method === "GET") return sendJson(response, 200, mails);
    if (url.pathname.startsWith("/usage/")) {
      const { status, body } = usageAnswer(url, request.headers.authorization);
      return sendJson(response, status, body);
    }
    const body = JSON.parse((await bodyOf(request)).toString() || "{}");
    if (url.pathname === "/sql") {
      try {
        return sendJson(response, 200, { results: await run(body.queries) });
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
    mails,
    async close() {
      server.closeAllConnections();
      await new Promise((closed) => server.close(closed));
    },
  };
}
