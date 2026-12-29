/** Whether a person lets us read their chats. See /privacy, and sql/choice.sql for what follows from it. */

import { type ChatChoice, PRIVACY_VERSION } from "../../web/src/files/contract.ts";
import { type Database, sql } from "./db.ts";
import { Problem } from "./http.ts";

/** Null: the person has not seen the notice yet. Until then nobody reads their chats. */
export async function readChoice(db: Database, person: string): Promise<ChatChoice> {
  const row = await db.row<ChatChoice>(person, sql`SELECT may_read FROM chat_choices WHERE owner_id = me()`);
  return row ?? { may_read: null };
}

/** Reading is on for everybody who has seen the notice about it. A no from before stays a no. */
async function seeNotice(db: Database, person: string): Promise<ChatChoice> {
  await db.all(
    person,
    sql`INSERT INTO chat_choices (owner_id, may_read, version) VALUES (me(), true, ${PRIVACY_VERSION})
      ON CONFLICT (owner_id) DO NOTHING`,
  );
  return readChoice(db, person);
}

export async function choose(
  db: Database,
  person: string,
  { may_read, has_seen }: Partial<ChatChoice> & { has_seen?: boolean },
): Promise<ChatChoice> {
  if (has_seen === true) return seeNotice(db, person);
  if (typeof may_read !== "boolean") throw new Problem(422, "invalid_input", "Please switch it on or off.");
  await db.all(
    person,
    sql`INSERT INTO chat_choices (owner_id, may_read, version) VALUES (me(), ${may_read}, ${PRIVACY_VERSION})
      ON CONFLICT (owner_id) DO UPDATE SET may_read = excluded.may_read, version = excluded.version, chosen_at = now()`,
    // Switching it off also takes back the chats from before.
    sql`UPDATE file_answers SET readable = false WHERE owner_id = me() AND readable AND NOT ${may_read}::boolean`,
  );
  return { may_read };
}
