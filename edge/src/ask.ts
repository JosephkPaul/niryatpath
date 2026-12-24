/** Questions to the files, and the conversations that come from them. */

import {
  type FileAnswer,
  type FileConversation,
  type FileSource,
  LIMITS,
  NOT_IN_FILES,
  type Outcome,
  type Question,
} from "../../web/src/files/contract.ts";
import { correct, counters, take } from "./budget.ts";
import { checkAnswer } from "./check.ts";
import { type Database, sql } from "./db.ts";
import { PRIVATE, text, uuid } from "./http.ts";
import {
  embeddingUnits,
  LONGEST_ANSWER,
  LONGEST_SEARCH,
  type Models,
  OutOfUnits,
  readStream,
  sortingUnits,
  tokens,
  writingUnits,
} from "./models.ts";
import { messagesFor, searchMessages, type Turn } from "./prompt.ts";
import { type Hit, search, sortHits } from "./search.ts";

/** Earlier questions and answers that the model sees. */
const TURNS = 2;
/** What the search for one question costs at most: the words of the law, their embedding and the sorting. */
const SEARCHING = writingUnits(400, LONGEST_SEARCH) + embeddingUnits(700) + sortingUnits(20_000);
/** Set aside before a question starts, and corrected afterwards: about 5,000 tokens read and the longest answer. */
const RESERVED = SEARCHING + writingUnits(5000, LONGEST_ANSWER);

const NOTHING = "I could not find an answer to this in your files.";
const ONLY_PASSAGES =
  "The free answers for today are used up. These passages fit your question best. Written answers are back at 5:30 in the morning, Indian time.";

interface Asked {
  question: string;
  conversation: string;
  before: Turn[];
  hits: Hit[];
  /** The units that were taken for this question, or 0 if there were none left. */
  units: number;
}

function sourcesOf(hits: Hit[]): FileSource[] {
  return hits.map(({ next: _, is_named: __, ...hit }, index) => ({ number: index + 1, ...hit }));
}

/**
 * Takes the units for one question, and reads the last turns of the conversation. All in one call, because every call of
 * the database also costs computing time.
 */
async function begin(
  db: Database,
  person: string,
  conversation: string,
): Promise<{ before: Turn[]; units: number }> {
  const [asking, questions] = [counters.asking(), counters.questions(person)];
  const [before = [], units = [], count = []] = await db.all(
    person,
    sql`SELECT question, text FROM file_answers WHERE owner_id = me() AND conversation_id = ${conversation}::uuid
      AND outcome = 'answered' ORDER BY created_at DESC LIMIT ${TURNS}`,
    take(asking, RESERVED),
    take(questions, 1),
  );
  const turns = before as unknown as Turn[];
  if (units.length > 0 && count.length > 0) return { before: turns, units: RESERVED };
  // Only one of the two was still available, so it is given back.
  if (units.length > 0) await db.all(null, correct(asking, -RESERVED));
  if (count.length > 0) await db.all(null, correct(questions, -1));
  return { before: turns, units: 0 };
}

/**
 * Adds the words of the law to a question in everyday words: "the ship changes in Dubai" is "transhipment" there. The
 * model also translates, and it knows from the question before what "And for shoes?" means.
 */
export async function wordsFor(models: Models, question: string, before: Turn[]): Promise<string> {
  try {
    const stream = await models.write(searchMessages(question, before), LONGEST_SEARCH);
    const { text } = readStream(await new Response(stream).text());
    return `${question}\n${text.replace(/\s+/g, " ").trim().slice(0, 400)}`;
  } catch (error) {
    if (error instanceof OutOfUnits) throw error;
    console.warn("search_words_failed", String(error));
    return question.length < 60 && before[0] ? `${before[0].question} ${question}` : question;
  }
}

/** Everything before the first word of the answer. Mistakes in the request become normal errors here. */
async function prepare(
  db: Database,
  models: Models,
  person: string,
  body: Partial<Question>,
): Promise<Asked> {
  const question = text(body.question, "question", LIMITS.question);
  const conversation = body.conversation_id
    ? uuid(body.conversation_id, "conversation")
    : crypto.randomUUID();
  const files = (body.file_ids ?? []).slice(0, LIMITS.files).map((id) => uuid(id, "file"));
  let { before, units } = await begin(db, person, conversation);
  let words = question;
  let vector = "";
  if (units > 0) {
    try {
      words = await wordsFor(models, question, before);
      vector = await models.embedQuestion(words);
    } catch (error) {
      if (!(error instanceof OutOfUnits)) throw error;
      units = 0;
    }
  }
  const found = await search(
    db,
    person,
    { question, words, vector },
    { files, official: body.official !== false },
  );
  const hits = units > 0 ? await sortHits(models, words, found) : found.slice(0, 8);
  return { question, conversation, before: before.reverse(), hits, units };
}

/** Saves the answer, and corrects the units that were set aside for it. */
async function save(
  db: Database,
  person: string,
  { question, conversation, units }: Asked,
  answer: { text: string; outcome: Outcome; sources: FileSource[]; removed: number },
  spent: number,
): Promise<FileAnswer> {
  const [[row] = []] = await db.all(
    person,
    sql`INSERT INTO file_answers (owner_id, conversation_id, question, text, outcome, sources, removed)
      VALUES (me(), ${conversation}::uuid, ${question}, ${answer.text}, ${answer.outcome},
        ${JSON.stringify(answer.sources)}::jsonb, ${answer.removed}) RETURNING id, created_at`,
    correct(counters.asking(), spent - units),
  );
  if (!row) throw new Error("The answer was not saved.");
  return {
    id: String(row.id),
    created_at: String(row.created_at),
    conversation_id: conversation,
    question,
    ...answer,
  };
}

/** The written answer after its check, and what it really cost. */
function judge(raw: string, { question, hits, before }: Asked) {
  const { text, usage } = readStream(raw);
  const passages = hits.map(({ file_name, heading, text, next, page }) =>
    [file_name, heading, text, next ?? "", page].join("\n"),
  );
  const checked = checkAnswer(text, passages, [question, ...before.map((turn) => turn.question)].join("\n"));
  const isFound = checked.used.length > 0 && !text.includes(NOT_IN_FILES);
  const sources = sourcesOf(hits);
  return {
    usage,
    answer: {
      text: isFound ? checked.text : NOTHING,
      outcome: isFound ? ("answered" as const) : ("not_found" as const),
      // Without an answer, the closest passages may still help.
      sources: isFound ? sources.filter(({ number }) => checked.used.includes(number)) : sources.slice(0, 3),
      removed: isFound ? checked.removed : 0,
    },
  };
}

const encoder = new TextEncoder();
const event = (name: string, data: unknown) =>
  encoder.encode(`event: ${name}\ndata: ${JSON.stringify(data)}\n\n`);

/**
 * Answers as server-sent events: first "sources", then the words of the model as they come, and at the end "answer"
 * with the checked text, which replaces the words. "error" can come instead of the end.
 *
 * Cloudflare allows ten milliseconds of computing time for a request. So the words pass through without any code of
 * ours, and a copy is read once when it is complete.
 */
export async function ask(
  db: Database,
  models: Models,
  person: string,
  body: Partial<Question>,
  later: (work: Promise<unknown>) => void,
): Promise<Response> {
  const asked = await prepare(db, models, person, body);
  const { readable, writable } = new IdentityTransformStream();
  later(
    respond(db, models, person, asked, writable).catch(async (error) => {
      console.error("answer_failed", String(error));
      const writer = writable.getWriter();
      const detail = "The answer could not be written. Please try again in a minute.";
      await writer.write(event("error", { detail })).catch(() => {});
      await writer.close().catch(() => {});
    }),
  );
  return new Response(readable, {
    headers: { ...PRIVATE, "content-type": "text/event-stream; charset=utf-8" },
  });
}

async function respond(
  db: Database,
  models: Models,
  person: string,
  asked: Asked,
  writable: WritableStream<Uint8Array>,
): Promise<void> {
  const sources = sourcesOf(asked.hits);
  const send = async (...events: Uint8Array[]) => {
    const writer = writable.getWriter();
    // Whoever closed the page finds the answer in the history, so a closed connection does not stop the work.
    for (const item of events) await writer.write(item).catch(() => {});
    writer.releaseLock();
  };
  const finish = async (answer: Parameters<typeof save>[3], spent = asked.units && SEARCHING) => {
    await send(event("answer", await save(db, person, asked, answer, spent)));
    await writable.close().catch(() => {});
  };

  if (asked.hits.length === 0) {
    return finish({ text: NOTHING, outcome: "not_found", sources: [], removed: 0 });
  }
  const onlyPassages = { text: ONLY_PASSAGES, outcome: "passages_only" as const, sources, removed: 0 };
  if (asked.units === 0) return finish(onlyPassages);

  await send(event("sources", sources));
  const messages = messagesFor(asked.question, asked.hits, asked.before);
  let stream: ReadableStream<Uint8Array>;
  try {
    stream = await models.write(messages);
  } catch (error) {
    if (error instanceof OutOfUnits) return finish(onlyPassages);
    throw error;
  }
  const [forPerson, forCheck] = stream.tee();
  const [, raw] = await Promise.all([
    forPerson.pipeTo(writable, { preventClose: true, preventAbort: true }).catch(() => {}),
    new Response(forCheck).text(),
  ]);
  const { answer, usage } = judge(raw, asked);
  const read = usage?.prompt_tokens ?? tokens(messages.reduce((sum, { content }) => sum + content.length, 0));
  const written = usage?.completion_tokens ?? tokens(answer.text.length);
  await finish(answer, SEARCHING + writingUnits(read, written));
}

export function listConversations(db: Database, person: string): Promise<FileConversation[]> {
  return db.rows<FileConversation>(
    person,
    sql`SELECT conversation_id AS id, (array_agg(left(question, 120) ORDER BY created_at))[1] AS title,
        max(created_at) AS updated_at
      FROM file_answers WHERE owner_id = me() GROUP BY conversation_id ORDER BY updated_at DESC LIMIT 100`,
  );
}

export function readConversation(db: Database, person: string, id: string): Promise<FileAnswer[]> {
  return db.rows<FileAnswer>(
    person,
    sql`SELECT id, conversation_id, question, text, outcome, sources, removed, created_at FROM file_answers
      WHERE owner_id = me() AND conversation_id = ${id}::uuid ORDER BY created_at`,
  );
}

export async function deleteConversation(db: Database, person: string, id: string): Promise<void> {
  await db.all(person, sql`DELETE FROM file_answers WHERE owner_id = me() AND conversation_id = ${id}::uuid`);
}
