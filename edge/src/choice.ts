/** Whether a person lets us read their chats. See /privacy, and sql/choice.sql for what follows from it. */

import { type ChatChoice, PRIVACY_VERSION } from "../../web/src/files/contract.ts";
import { type Database, sql } from "./db.ts";
import { Problem } from "./http.ts";

/** Null: the person has not said anything yet, which counts as no. */
export async function readChoice(db: Database, person: string): Promise<ChatChoice> {
  const row = await db.row<ChatChoice>(person, sql`SELECT may_read FROM chat_choices WHERE owner_id = me()`);
  return row ?? { may_read: null };
}

export async function choose(db: Database, person: string, { may_read }: Partial<ChatChoice>) {
  if (typeof may_read !== "boolean") throw new Problem(422, "invalid_input", "Please say yes or no.");
  await db.all(
    person,
    sql`INSERT INTO chat_choices (owner_id, may_read, version) VALUES (me(), ${may_read}, ${PRIVACY_VERSION})
      ON CONFLICT (owner_id) DO UPDATE SET may_read = excluded.may_read, version = excluded.version, chosen_at = now()`,
    // A no also takes back the chats that a yes had opened.
    sql`UPDATE file_answers SET readable = false WHERE owner_id = me() AND readable AND NOT ${may_read}::boolean`,
  );
  return { may_read };
}
