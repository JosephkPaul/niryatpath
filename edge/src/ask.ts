/** Questions to the files, and the conversations that come from them. */

import {
  DIVIDER,
  divide,
  type FileAnswer,
  type FileConversation,
  type FileSource,
  LIMITS,
  NOT_DIRECTLY,
  NOT_IN_FILES,
  NOTHING_FOUND,
  type Outcome,
  type Question,
  withReplies,
} from "../../web/src/files/contract.ts";
import { correct, counters, take } from "./budget.ts";
import { checkAnswer } from "./check.ts";
import { type Database, sql } from "./db.ts";
import { claimsWithCare, type Guarded, guarded, payWithCare, shown, warningAbout } from "./guard.ts";
import { PRIVATE, text, uuid, within } from "./http.ts";
import {
  embeddingUnits,
  LONGEST_ADVICE,
  LONGEST_ANSWER,
  LONGEST_SEARCH,
  type Message,
  type Models,
  OutOfUnits,
  readStream,
  sortingUnits,
  tokens,
  writingUnits,
} from "./models.ts";
import {
  adviceMessages,
  factMessages,
  isSmallTalk,
  nearestMessages,
  searchMessages,
  TOO_WIDE,
  type Turn,
  talkMessages,
  today,
} from "./prompt.ts";
import { BEST, type Hit, LONGEST_CHOICE, type Scope, search, sortHits } from "./search.ts";

/** Earlier questions and answers that the model sees. */
const TURNS = 3;
/** What the search for one question costs at most: the words of the law, their embedding, the sorting and the choice. */
const SEARCHING =
  writingUnits(700, LONGEST_SEARCH) +
  embeddingUnits(1000) +
  sortingUnits(20_000) +
  writingUnits(2200, LONGEST_CHOICE);
/** Set aside before a question starts, and corrected afterwards: the facts with their ten passages, and the advice without them. */
const RESERVED = SEARCHING + writingUnits(5000, LONGEST_ANSWER) + writingUnits(2500, LONGEST_ADVICE);

const BACK = "Written answers are back at 5:30 in the morning, Indian time.";
const ONLY_PASSAGES = `The free answers for today are used up. These passages fit your question best. ${BACK}`;
const NOT_EVEN_PASSAGES = `The free answers for today are used up. Until then the search needs the words of the texts, and yours are not in them. ${BACK}`;
const UNPROVEN =
  "The answer did not pass the check of its sources, so it is not shown. These passages come closest. You can ask again with other words.";
const CUT_OFF = "This answer is not complete, because it got too long. Please ask about one part of it.";
/** Seconds for a written answer. A model that has gone silent must not keep a question for ever. */
const PATIENCE = 90;

/** What an answer is made from, and what it is checked with. */
export interface Material {
  question: string;
  /** The last turns, the oldest first. */
  before: Turn[];
  passages: Guarded[];
}

interface Asked extends Material {
  conversation: string;
  /** The units that were taken for this question, or 0 if there were none left. */
  units: number;
}

/** The person sees the whole passage, also what the model did not read. */
function sourcesOf(passages: Guarded[]): FileSource[] {
  return passages.map(({ hit: { next: _, is_named: __, ...hit } }, index) => ({ number: index + 1, ...hit }));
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
    sql`SELECT question, text, outcome,
        CASE WHEN row_number() OVER (ORDER BY created_at DESC) = 1 THEN sources END AS sources
      FROM file_answers WHERE owner_id = me() AND conversation_id = ${conversation}::uuid ORDER BY created_at DESC LIMIT ${TURNS}`,
    take(asking, RESERVED),
    take(questions, 1),
  );
  const turns = (before as unknown as Turn[]).reverse();
  if (units.length > 0 && count.length > 0) return { before: turns, units: RESERVED };
  // Only one of the two was still available, so it is given back.
  if (units.length > 0) await db.all(null, correct(asking, -RESERVED));
  if (count.length > 0) await db.all(null, correct(questions, -1));
  return { before: turns, units: 0 };
}

/** The question that an answer ends with, or "". */
export function askedBack(text: string): string {
  const [advice] = withReplies(divide(text)[1]);
  return /[^.!?\n]*\?(?=\W*$)/.exec(advice)?.[0].trim() ?? "";
}

/** The turn that a short message may go on from. The reply to a question of the assistant can be longer. */
function continued(question: string, before: Turn[]): Turn | undefined {
  const last = before.at(-1);
  return last && question.length < (askedBack(last.text) ? 120 : 60) ? last : undefined;
}

/** "And for shoes?" means nothing to a search without the question before, and neither does "Cotton shirts, to Germany". */
export function standalone(question: string, before: Turn[]): string {
  const last = continued(question, before);
  return last ? `${last.question} ${question}` : question;
}

/** Sources of the last answer that stay with a short message. */
const KEPT = 3;

/** "What does this mean?" is about the last answer, and no search can find that. So its sources take the last places. */
export function withLastSources(hits: Hit[], question: string, before: Turn[], scope: Scope): Hit[] {
  const isWanted = ({ file_id, url }: FileSource) =>
    url ? scope.official : scope.files.length === 0 || scope.files.includes(file_id);
  const isNew = ({ file_id, page, text }: FileSource) =>
    !hits.some((hit) => hit.file_id === file_id && hit.page === page && hit.text === text);
  const last = continued(question, before)?.sources ?? [];
  const kept = last.filter(isWanted).slice(0, KEPT).filter(isNew);
  const added = kept.map(({ number: _, ...source }): Hit => ({ ...source, is_named: false, next: null }));
  return [...hits.slice(0, BEST - added.length), ...added];
}

/** For the words of the search. It knows only questions, so the one of the assistant goes with them. */
const withQuestionsBack = (before: Turn[]) =>
  before.map((turn) => {
    const back = askedBack(turn.text);
    return back ? { ...turn, question: `${turn.question} (then we asked: ${back})` } : turn;
  });

/**
 * Adds the words of the law to a question in everyday words: "the ship changes in Dubai" is "transhipment" there. The
 * model also translates, and it knows from the question before what "And for shoes?" means.
 */
export async function wordsFor(models: Models, question: string, before: Turn[]): Promise<string> {
  try {
    const stream = await models.write(searchMessages(question, withQuestionsBack(before)), LONGEST_SEARCH);
    const { text } = readStream(await within(20, new Response(stream).text(), "The model for the search"));
    return `${question}\n${text.replace(/\s+/g, " ").trim().slice(0, 600)}`;
  } catch (error) {
    if (error instanceof OutOfUnits) throw error;
    console.warn("search_words_failed", String(error));
    return standalone(question, before);
  }
}

/** Everything before the first word of the answer. Mistakes in the request become normal errors here. */
async function prepare(
  db: Database,
  models: Models,
  person: string,
  body: Partial<Question>,
): Promise<Asked> {
  const question = text(shown(body.question), "question", LIMITS.question);
  const conversation = body.conversation_id
    ? uuid(body.conversation_id, "conversation")
    : crypto.randomUUID();
  const chosen = Array.isArray(body.file_ids) ? body.file_ids : [];
  const files = chosen.slice(0, LIMITS.files).map((id) => uuid(id, "file"));
  let { before, units } = await begin(db, person, conversation);
  if (isSmallTalk(question)) return { question, conversation, before, passages: [], units };
  const alone = standalone(question, before);
  let words = alone;
  let vectors: string[] = [];
  if (units > 0) {
    try {
      words = await wordsFor(models, question, before);
      vectors = await models.embedQuestions([words, alone]);
    } catch (error) {
      // Without the meaning, the search goes on with words alone.
      if (error instanceof OutOfUnits) units = 0;
      else console.warn("embedding_failed", String(error));
    }
  }
  const scope = { files, official: body.official !== false };
  const found = await search(db, person, { question: alone, words, vectors }, scope);
  const hits = units > 0 ? await sortHits(models, { question: alone, words }, found) : found.slice(0, BEST);
  const passages = withLastSources(hits, question, before, scope).map(guarded);
  return { question, conversation, before, passages, units };
}

/** Saves the answer, and corrects the units that were set aside for it. */
async function save(
  db: Database,
  person: string,
  { question, conversation, units, passages }: Asked,
  answer: { text: string; outcome: Outcome; sources: FileSource[]; removed: number },
  spent: number,
): Promise<FileAnswer> {
  // What was read from a PDF of the person can be in the answer, and from there in all later ones of the conversation.
  const isWithoutOwn = passages.every(({ hit }) => hit.url !== "");
  const [[row] = []] = await db.all(
    person,
    sql`INSERT INTO file_answers (owner_id, conversation_id, question, text, outcome, sources, removed, readable)
      VALUES (me(), ${conversation}::uuid, ${question}, ${answer.text}, ${answer.outcome},
        ${JSON.stringify(answer.sources)}::jsonb, ${answer.removed}, ${isWithoutOwn}::boolean
          AND EXISTS (SELECT FROM chat_choices WHERE owner_id = me() AND may_read)
          AND NOT EXISTS (SELECT FROM file_answers WHERE owner_id = me() AND NOT readable
            AND conversation_id = ${conversation}::uuid)) RETURNING id, created_at`,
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

/** NOT_DIRECTLY says this already. */
const SAID_ALREADY = /\bthe (?:passages|texts|documents|files) do not [^.\n]*\./gi;
/** A small model often begins like this and then quotes the rule that decides the case. Many people would stop reading here. */
const FIRST_NO =
  /^\s*the (?:\w+ )?(?:passages|texts|documents|files) do not [^\n]*?[.!?]["”’)]*(?=\n|$|\s+(?:[*-]|\p{Lu}))\s*/iu;
/** Up to the end of the last sentence. */
const whole = (text: string) => /^[\s\S]*[.!?।](?:["”’)*]|\s?\[\d{1,2}\])*/.exec(text)?.[0] ?? "";

/** Replies to tap below an answer. */
const REPLIES = 3;

/** Nobody should tap a question that leads to a wrong value on an invoice. Whoever types it gets the honest way. */
const EVASION =
  /\b(?:lower|reduce|less|smaller|split|undervalue|hide|avoid)\b.*\b(?:value|invoice|parcels?|batch(?:es)?|shipments?|customs|duty|checks?)\b|\bdeclare\b.*\b(?:as|instead)\b|\bas (?:an? )?\W?gifts?\b|\b(?:no ?(?:one|body)) (?:checks?|notices?|sees?)\b/i;

const together = (...parts: string[]) => parts.filter(Boolean).join("\n\n");

/** What the model wrote, before its check. Only a talk has no facts. */
export interface Draft {
  facts: string;
  advice: string;
  /** False if the last part of it was cut off. */
  isComplete: boolean;
}

export const isNothing = (facts: string) => new RegExp(`^\\W*${NOT_IN_FILES}\\W*$`).test(facts);
/** The closest rule takes the place of the missing answer. For a wish that no rule can answer, nothing is missing. */
export const withNearest = (nearest: string) =>
  nearest.includes(TOO_WIDE) ? "" : `${NOT_IN_FILES}\n${nearest}`;

/** The written answer after its check. */
export function judge(draft: Draft, { question, before, passages }: Material) {
  const { facts, isComplete } = draft;
  const advice = draft.advice.replaceAll(NOT_IN_FILES, "").trim();
  const isCut = !isComplete && !advice;
  const texts = passages.map(({ read }) => [read.heading, read.text, read.next ?? ""].join("\n"));
  const context = [
    question,
    today(),
    ...before.map((turn) => turn.question),
    ...passages.map(({ read }) => read.file_name),
  ].join("\n");
  // The word for "nothing" stands at the beginning. Behind a proven answer it means that a part is missing, which the answer says.
  const [first = "", ...others] = facts.split(NOT_IN_FILES);
  const isFound = facts !== "" && (others.length === 0 || /\[\d/.test(first));
  const behind = isFound
    ? first.replace(FIRST_NO, "")
    : others
        .join(" ")
        .replace(SAID_ALREADY, "")
        .replace(/^[\s.:]+/, "");
  const isIndirect = !isFound || (behind !== first && /\[\d/.test(behind));
  const written = isIndirect ? behind : first;
  const checked = checkAnswer(isCut ? whole(written) : written, texts, context);
  const help = checkAnswer(isComplete ? advice : whole(advice), texts, context, { isAdvice: true });
  const [steps, replies] = withReplies(help.text);
  const tapped = replies
    .filter((reply) => !EVASION.test(reply))
    .slice(0, REPLIES)
    .map((reply) => `> ${reply}`);
  const below = steps ? [DIVIDER, steps, tapped.join("\n")] : [];

  const sources = sourcesOf(passages);
  const usedBy = (...numbers: number[]) => sources.filter(({ number }) => numbers.includes(number));
  if (!facts && steps) {
    const own = usedBy(...help.used);
    return { text: together(...below), outcome: "talk" as const, sources: own, removed: help.removed };
  }
  const isAnswer = isFound && checked.used.length > 0;
  const warnings = passages
    .filter(({ hasOrders }, index) => hasOrders && (!isAnswer || checked.used.includes(index + 1)))
    .map(({ hit }) => warningAbout(hit));
  // Without a source there is no answer. The closest passages may still help. Advice goes too if it builds on a refused answer.
  if (checked.used.length === 0) {
    const parts = isFound ? [UNPROVEN, ...warnings] : [NOTHING_FOUND, ...warnings, ...below];
    return {
      text: together(...parts),
      outcome: "not_found" as const,
      sources: sources.slice(0, 3),
      removed: 0,
    };
  }
  const used = usedBy(...checked.used, ...help.used);
  const own = new Set(used.filter(({ url }) => url === "").map(({ number }) => number));
  const said = `${checked.text}\n${steps}`;
  const care = [own.size > 0 ? payWithCare(said) : "", claimsWithCare(said, own)];
  const above = [isIndirect ? NOT_DIRECTLY : "", checked.text, ...care, ...warnings, isCut ? CUT_OFF : ""];
  return {
    text: together(...above, ...below),
    outcome: isFound ? ("answered" as const) : ("not_found" as const),
    sources: used,
    removed: checked.removed + help.removed,
  };
}

/** What a written text really cost. */
function costOf(messages: Message[], raw: string): number {
  const { text, usage } = readStream(raw);
  const read = usage?.prompt_tokens ?? tokens(messages.reduce((sum, { content }) => sum + content.length, 0));
  return writingUnits(read, usage?.completion_tokens ?? tokens(text.length));
}

/** Sends the words of the model to the person as they come, and returns them when they are complete. */
async function passOn(
  stream: ReadableStream<Uint8Array>,
  writable: WritableStream<Uint8Array>,
): Promise<string> {
  const [forPerson, forCheck] = stream.tee();
  const stop = new AbortController();
  const passing = forPerson
    .pipeTo(writable, { preventClose: true, preventAbort: true, signal: stop.signal })
    .catch(() => {});
  try {
    return await within(PATIENCE, new Response(forCheck).text(), "The writer");
  } catch (error) {
    stop.abort();
    throw error;
  } finally {
    await passing; // only then is the way to the person free again
  }
}

const encoder = new TextEncoder();
const event = (name: string, data: unknown) =>
  encoder.encode(`event: ${name}\ndata: ${JSON.stringify(data)}\n\n`);
/** Words of ours between the words of the model, in the same form. */
const words = (response: string) => encoder.encode(`data: ${JSON.stringify({ response })}\n\n`);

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
      await giveBack(db, person, asked).catch(() => {});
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

/** A question without an answer does not count, and only the search has cost something. */
async function giveBack(db: Database, person: string, { units }: Asked): Promise<void> {
  if (units === 0) return;
  await db.all(null, correct(counters.asking(), SEARCHING - units), correct(counters.questions(person), -1));
}

async function respond(
  db: Database,
  models: Models,
  person: string,
  asked: Asked,
  writable: WritableStream<Uint8Array>,
): Promise<void> {
  const sources = sourcesOf(asked.passages);
  const read = asked.passages.map((passage) => passage.read);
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

  const isEmpty = sources.length === 0;
  const onlyPassages = {
    text: isEmpty ? NOT_EVEN_PASSAGES : ONLY_PASSAGES,
    outcome: "passages_only" as const,
    sources,
    removed: 0,
  };
  if (asked.units === 0) return finish(onlyPassages);

  await send(event("sources", sources));
  let spent = SEARCHING;
  /** Asks the model, and shows its words as they come. */
  const write = async (messages: Message[], longest?: number, isShown = true) => {
    const stream = await models.write(messages, longest);
    const raw = isShown
      ? await passOn(stream, writable)
      : await within(PATIENCE, new Response(stream).text(), "The writer");
    spent += costOf(messages, raw);
    const { text, isComplete } = readStream(raw);
    return { text: divide(text).join("\n").trim(), isComplete };
  };
  const { question, before } = asked;

  let draft: Draft;
  try {
    if (isEmpty && isSmallTalk(question)) {
      const { text, isComplete } = await write(talkMessages(question, before), LONGEST_ADVICE);
      draft = { facts: "", advice: text, isComplete };
    } else {
      const { text, isComplete } = isEmpty
        ? { text: NOT_IN_FILES, isComplete: true }
        : await write(factMessages(question, read, before));
      draft = { facts: text, advice: "", isComplete };
    }
  } catch (error) {
    if (error instanceof OutOfUnits) return finish(onlyPassages);
    throw error;
  }
  if (draft.facts && draft.isComplete) {
    try {
      let closest = "";
      if (isNothing(draft.facts) && !isEmpty) {
        closest = (await write(nearestMessages(question, read), undefined, false)).text;
        draft.facts = withNearest(closest);
        if (draft.facts) await send(words(`\n${closest}`));
      }
      await send(words(`\n${DIVIDER}\n`));
      const known = draft.facts.replaceAll(NOT_IN_FILES, "").trim();
      const { text, isComplete } = await write(adviceMessages(question, known, before), LONGEST_ADVICE);
      Object.assign(draft, { advice: text, isComplete });
    } catch (error) {
      console.warn("advice_failed", String(error)); // the facts are still true
    }
  }
  const answer = judge(draft, asked);
  if (answer.text.startsWith(UNPROVEN)) {
    // Nothing of a refused answer is kept, but the person needs a way to go on. This call sees no passages and states no rule.
    try {
      const { text, isComplete } = await write(talkMessages(question, before), LONGEST_ADVICE, false);
      const talk = judge({ facts: "", advice: text, isComplete }, { ...asked, passages: [] });
      if (talk.text.startsWith(DIVIDER)) answer.text = together(answer.text, talk.text);
    } catch (error) {
      console.warn("way_on_failed", String(error));
    }
  }
  await finish(answer, spent);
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
