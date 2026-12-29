/** Who may use the app, and how they sign in: with a code by email. Nobody has a password that could be stolen. */

import type { Person } from "../../web/src/files/contract.ts";
import { counters, isTaken, PEOPLE } from "./budget.ts";
import { type Database, sql } from "./db.ts";
import type { Env } from "./env.ts";
import { done, invalid, limitReached, notFound, Problem, text } from "./http.ts";
import { type Mail, sendMail } from "./mail.ts";
import { createToken, fingerprint, sessionCookie } from "./session.ts";
import type { Storage } from "./storage.ts";

const CODE_MINUTES = 10;
/** Wrong codes before a new one is needed. */
const TRIES = 5;
const TOO_MANY = "Too many attempts. Please wait 15 minutes and try again.";

/** Strict on purpose: the address becomes part of a conversation with the mail server. */
const EMAIL = /^[a-z0-9._%+-]{1,64}@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}$/;

function email(value: unknown): string {
  const address = text(value, "email", 254).toLowerCase();
  if (!EMAIL.test(address)) throw invalid("This does not look like an email address.");
  return address;
}

/** Six digits, each number equally likely. */
function randomCode(): string {
  const highest = 4_294_000_000; // the largest multiple of a million below 2^32
  for (;;) {
    const [value = highest] = crypto.getRandomValues(new Uint32Array(1));
    if (value < highest) return String(value % 1_000_000).padStart(6, "0");
  }
}

/** Sends an email and counts it. An email that was sent stays sent, also if the counting fails. */
async function deliverMail(env: Env, db: Database, mail: Mail): Promise<void> {
  await sendMail(env, mail);
  await isTaken(db, counters.mails(), 1).catch((error) =>
    console.error("mail_not_counted", String(error).slice(0, 200)),
  );
}

async function brake(request: Request, env: Env, db: Database, kind: string, address: string): Promise<void> {
  const visitor = request.headers.get("cf-connecting-ip") ?? "local";
  const who = await fingerprint(env.JWT_SECRET, `${kind}:${address}`);
  const where = await fingerprint(env.JWT_SECRET, `${kind}:${visitor}`);
  const isAllowed =
    // The visitor first: who was already refused must not use up the attempts of somebody else.
    (await isTaken(db, counters.attempts(where.slice(0, 40), 30), 1)) &&
    (await isTaken(db, counters.attempts(who.slice(0, 40), 5), 1)) &&
    (kind !== "code" || (await isTaken(db, counters.codes(who.slice(0, 40)), 1)));
  if (!isAllowed) throw limitReached(TOO_MANY);
}

/** Says the same for every address, so nobody can find out who uses the app. */
export async function sendCode(
  request: Request,
  env: Env,
  db: Database,
  body: Partial<{ email: string }>,
  later: (work: Promise<unknown>) => void,
): Promise<Response> {
  const address = email(body.email);
  await brake(request, env, db, "code", address);
  const deliver = async () => {
    const person = await db.row(null, sql`SELECT id FROM users WHERE email = ${address} AND is_active`);
    if (!person) return;
    const code = randomCode();
    const hash = await fingerprint(env.JWT_SECRET, `${address}:${code}`);
    await db.all(
      null,
      sql`INSERT INTO sign_in_codes (email, code_hash, expires_at)
        VALUES (${address}, ${hash}, now() + make_interval(mins => ${CODE_MINUTES}))
        ON CONFLICT (email) DO UPDATE SET code_hash = excluded.code_hash, expires_at = excluded.expires_at, tries = 0`,
    );
    await deliverMail(env, db, {
      to: address,
      subject: `${code} is your NiryatPath code`,
      text: `Your code to sign in to NiryatPath is ${code}.\n\nIt is valid for ${CODE_MINUTES} minutes. Nobody from NiryatPath will ever ask you for it. If you did not want to sign in, you can ignore this email.\n`,
    });
  };
  later(deliver().catch((error) => console.error("code_not_sent", String(error))));
  return done();
}

export async function signIn(
  request: Request,
  env: Env,
  db: Database,
  body: Partial<{ email: string; code: string }>,
): Promise<Response> {
  const address = email(body.email);
  const code = text(body.code, "code", 20).replace(/\D/g, "");
  await brake(request, env, db, "try", address);
  const stored = await db.row<{ code_hash: string }>(
    null,
    sql`UPDATE sign_in_codes SET tries = tries + 1
      WHERE email = ${address} AND expires_at > now() AND tries < ${TRIES} RETURNING code_hash`,
  );
  if (!stored || stored.code_hash !== (await fingerprint(env.JWT_SECRET, `${address}:${code}`))) {
    throw new Problem(401, "unauthorized", "The code is wrong or too old. Please ask for a new one.");
  }
  const [people = []] = await db.all(
    null,
    sql`SELECT id FROM users WHERE email = ${address} AND is_active`,
    sql`DELETE FROM sign_in_codes WHERE email = ${address}`,
  );
  const id = people[0]?.id;
  if (typeof id !== "string") throw notFound("account");
  return done(sessionCookie(request, await createToken(id, env.JWT_SECRET)));
}

/** The same shape as in the Python API, which may be asleep. */
export async function account(db: Database, person: Person) {
  const [[more] = [], [business] = []] = await db.all(
    person.id,
    sql`SELECT locale FROM users WHERE id = me()`,
    sql`SELECT name, iec, address, state, sector FROM businesses WHERE owner_id = me()`,
  );
  return { ...person, locale: more?.locale ?? "en", is_guest: false, business: business ?? null };
}

export function onlyStaff(person: Person): void {
  if (!person.is_staff) throw new Problem(403, "forbidden", "Only the operator of the app can do this.");
}

export function listPeople(db: Database, person: Person): Promise<Person[]> {
  onlyStaff(person);
  return db.rows<Person>(
    null,
    sql`SELECT id, email, name, is_staff FROM users WHERE is_active ORDER BY name, email`,
  );
}

export async function invite(db: Database, person: Person, body: Partial<Person>): Promise<Person> {
  onlyStaff(person);
  const address = email(body.email);
  const name = text(body.name, "name", 200);
  // "!" is no hash, so nobody can sign in to this account with a password.
  const invited = await db.row<Person>(
    null,
    sql`INSERT INTO users (id, email, name, password_hash, locale, is_active, is_staff, created_at)
      SELECT gen_random_uuid(), ${address}, ${name}, '!', 'en', true, false, now()
      WHERE (SELECT count(*) FROM users WHERE is_active) < ${PEOPLE}
      ON CONFLICT (email) DO NOTHING RETURNING id, email, name, is_staff`,
  );
  if (invited) return invited;
  const known = await db.row(null, sql`SELECT id FROM users WHERE email = ${address}`);
  if (known) throw new Problem(409, "conflict", "This person can already sign in.");
  throw limitReached(`The free limits are enough for ${PEOPLE} people. Remove somebody first.`);
}

/** Tells somebody by email how to sign in. A call of its own, so that it can be repeated when an email got lost. */
export async function sendInvitation(
  env: Env,
  db: Database,
  person: Person,
  id: string,
  app: string,
): Promise<void> {
  onlyStaff(person);
  const guest = await db.row<Person>(
    null,
    sql`SELECT email, name FROM users WHERE id = ${id}::uuid AND is_active`,
  );
  if (!guest) throw notFound("person");
  try {
    await deliverMail(env, db, {
      to: guest.email,
      subject: `${person.name} invites you to NiryatPath`,
      text: `Hello ${guest.name},

${person.name} (${person.email}) invites you to NiryatPath. There you can add your PDFs with trade rules and laws, and ask questions about them. Every answer shows the page that it comes from.

1. Open ${app}
2. Enter this email address: ${guest.email}
3. A second email brings you a code with six digits. Type it in, and you are signed in.

You need no password, and it costs nothing. If you do not know ${person.name}, you can ignore this email.
`,
    });
  } catch (error) {
    console.error("invitation_not_sent", String(error).slice(0, 200));
    throw new Problem(
      502,
      "mail_failed",
      `The email to ${guest.name} could not be sent. Please try again in a few minutes.`,
    );
  }
}

/** Deletes the person with all files, conversations and results. What is left of the PDFs goes at night, see `sweep`. */
export async function remove(
  db: Database,
  storage: Storage,
  person: Person,
  id: string,
  later: (work: Promise<unknown>) => void,
): Promise<void> {
  if (id !== person.id) onlyStaff(person);
  else if (person.is_staff) {
    const staff = await db.row<{ count: number }>(
      null,
      sql`SELECT count(*) FROM users WHERE is_staff AND is_active`,
    );
    if ((staff?.count ?? 0) < 2) {
      throw new Problem(
        409,
        "conflict",
        "You are the only operator, so nobody could invite people any more.",
      );
    }
  }
  // The files are visible only as their owner.
  const files = await db.rows<{ id: string }>(id, sql`SELECT id FROM files WHERE owner_id = me() LIMIT 30`);
  // The rows go first, and with them the access. That is one statement, so it cannot stop halfway.
  const gone = await db.row<{ forget_person: boolean }>(person.id, sql`SELECT forget_person(${id}::uuid)`);
  if (!gone?.forget_person) throw notFound("person");
  later(
    Promise.all(files.map((file) => storage.remove(id, file.id))).catch((error) =>
      console.error("pdfs_left_for_the_night", String(error).slice(0, 200)),
    ),
  );
}
