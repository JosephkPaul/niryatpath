/**
 * The public address of the live version, as a Cloudflare Worker. It answers everything about people and their PDFs
 * itself, and passes the rest on to the Python API.
 */

import type { ChatChoice, NewFile, Passage, Person, Question } from "../../web/src/files/contract.ts";
import { ask, deleteConversation, listConversations, readConversation } from "./ask.ts";
import { choose, readChoice } from "./choice.ts";
import { Database, sql } from "./db.ts";
import type { Env } from "./env.ts";
import {
  addPassages,
  createFile,
  deleteFile,
  finishFile,
  listFiles,
  openFile,
  sweep,
  uploadAgain,
} from "./files.ts";
import { done, json, Problem, readJson, uuid } from "./http.ts";
import { Models } from "./models.ts";
import {
  account,
  invite,
  listPeople,
  onlyStaff,
  remove,
  sendCode,
  sendInvitation,
  signIn,
} from "./people.ts";
import { freeServices } from "./services.ts";
import { currentPerson, refuseOtherSites, sessionCookie } from "./session.ts";
import { Storage } from "./storage.ts";
import "./warm.ts";
import { passOn, toolState } from "./tools.ts";

interface Call {
  request: Request;
  env: Env;
  db: Database;
  storage: Storage;
  models: Models;
  later: (work: Promise<unknown>) => void;
  /** The {id} in the path. */
  id: string;
  person: Person;
}

type Handler = (call: Call) => Promise<Response>;

/** Paths behind /api/v1/. "*" is an id. */
const ROUTES: Record<string, Handler> = {
  "GET auth/me": async ({ db, person }) => json(await account(db, person)),
  "DELETE auth/me": async ({ request, db, storage, person, later }) => {
    await remove(db, storage, person, person.id, later);
    return done(sessionCookie(request));
  },

  "GET choice": async ({ db, person }) => json(await readChoice(db, person.id)),
  "POST choice": async ({ request, db, person }) =>
    json(await choose(db, person.id, await readJson<ChatChoice>(request))),

  "GET files": async ({ db, person }) => json(await listFiles(db, person.id)),
  "POST files": async ({ request, db, storage, person }) =>
    json(await createFile(db, storage, person.id, await readJson<NewFile>(request)), { status: 201 }),
  "POST files/*/upload": async ({ db, storage, person, id }) =>
    json(await uploadAgain(db, storage, person.id, id)),
  "POST files/*/passages": async ({ request, db, models, person, id }) => {
    const body = await readJson<{ start: number; passages: Partial<Passage>[] }>(request);
    return json(await addPassages(db, models, person.id, id, body));
  },
  "POST files/*/ready": async ({ request, db, storage, person, id }) =>
    json(await finishFile(db, storage, person.id, id, await readJson<{ passages: number }>(request))),
  "POST files/*/open": async ({ db, storage, person, id }) =>
    json(await openFile(db, storage, person.id, id)),
  "DELETE files/*": async ({ db, storage, person, id }) => {
    await deleteFile(db, storage, person.id, id);
    return done();
  },

  "POST questions": async ({ request, db, models, person, later }) =>
    ask(db, models, person.id, await readJson<Question>(request), later),
  "GET questions": async ({ db, person }) => json(await listConversations(db, person.id)),
  "GET questions/*": async ({ db, person, id }) => json(await readConversation(db, person.id, id)),
  "DELETE questions/*": async ({ db, person, id }) => {
    await deleteConversation(db, person.id, id);
    return done();
  },

  "GET people": async ({ db, person }) => json(await listPeople(db, person)),
  "POST people": async ({ request, db, person }) =>
    json(await invite(db, person, await readJson<Person>(request)), { status: 201 }),
  "POST people/*/invitation": async ({ request, env, db, person, id }) => {
    await sendInvitation(env, db, person, id, new URL(request.url).origin);
    return done();
  },
  "DELETE people/*": async ({ db, storage, person, id, later }) => {
    await remove(db, storage, person, id, later);
    return done();
  },

  "GET services": async ({ env, db, storage, person }) => {
    onlyStaff(person);
    return json(await freeServices(env, db, storage));
  },

  "GET tools": async ({ env }) => json(await toolState(env)),
};

/** The only paths for people who have not signed in yet. */
const OPEN_ROUTES: Record<string, (call: Omit<Call, "person" | "id">) => Promise<Response>> = {
  "POST sign-in/code": async ({ request, env, db, later }) =>
    sendCode(request, env, db, await readJson(request), later),
  "POST sign-in": async ({ request, env, db }) => signIn(request, env, db, await readJson(request)),
  "POST sign-out": async ({ request }) => done(sessionCookie(request)),
  // The address that the pages of the Python API use.
  "POST auth/logout": async ({ request }) => done(sessionCookie(request)),
};

async function respond(request: Request, env: Env, later: Call["later"]): Promise<Response> {
  const { pathname } = new URL(request.url);
  if (!pathname.startsWith("/api/v1/")) throw new Problem(404, "not_found", "There is no such endpoint.");
  refuseOtherSites(request);
  const [area = "", id = "", ...rest] = pathname.slice("/api/v1/".length).split("/");
  const call = {
    request,
    env,
    db: new Database(env),
    storage: new Storage(env),
    models: new Models(env),
    later,
  };

  const open = OPEN_ROUTES[`${request.method} ${[area, id, ...rest].filter(Boolean).join("/")}`];
  if (open) return open(call);
  const person = await currentPerson(request, env, call.db);
  const direct = ROUTES[`${request.method} ${id ? `${area}/${id}` : area}`];
  if (direct && rest.length === 0) return direct({ ...call, person, id });
  const withId = ROUTES[`${request.method} ${[area, "*", ...rest].join("/")}`];
  if (withId) return withId({ ...call, person, id: uuid(id, "address") });
  return passOn(request, env);
}

export default {
  async fetch(request, env, context): Promise<Response> {
    try {
      return await respond(request, env, (work) => context.waitUntil(work));
    } catch (error) {
      if (error instanceof Problem) return error.toResponse();
      // The text of an error can contain a question, so only its beginning goes into the log.
      console.error("request_failed", String(error).slice(0, 200));
      return new Problem(500, "internal", "Something went wrong. Please try again in a minute.").toResponse();
    }
  },

  /** Once a night: old codes, old counters, and PDFs that belong to nobody any more. */
  async scheduled(_, env): Promise<void> {
    const db = new Database(env);
    await db.all(
      null,
      sql`DELETE FROM sign_in_codes WHERE expires_at < now()`,
      sql`DELETE FROM counters WHERE since < now() - interval '62 days'
        OR (name LIKE 'attempts:%' AND since < now() - interval '2 days')`,
    );
    await sweep(db, new Storage(env));
  },
} satisfies ExportedHandler<Env>;
