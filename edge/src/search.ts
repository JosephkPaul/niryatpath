/** Finds the passages for a question: by words, by meaning, and then sorted by a model that reads both together. */

import type { Box } from "../../web/src/files/contract.ts";
import { type Database, sql } from "./db.ts";
import type { Models } from "./models.ts";
import { choosingMessages } from "./prompt.ts";

/** Candidates from each of the two searches, and how many of them the sorting model reads. */
const CANDIDATES = 50;
const SORTED = 40;
/** How many of them the writer looks at, and how long its choice may be: six numbers with commas. */
export const LOOKED_AT = 20;
export const LONGEST_CHOICE = 40;
/** Passages of an article that the question names. */
const NAMED = 4;
/** What the writer gets, and how many of them may come from one article, so that a long one leaves room for others. */
export const BEST = 10;
const OF_ONE_ARTICLE = 2;
/** An annex is many tables under one heading. With two places, the lead limits for spices were sometimes left out. */
const OF_ONE_ANNEX = 4;

export interface Hit {
  file_id: string;
  file_name: string;
  page: number;
  heading: string;
  text: string;
  boxes: Box[];
  scanned: boolean;
  url: string;
  /** The question names this place. */
  is_named: boolean;
  /** The start of the following passage, for a sentence that goes on behind the end of a page. */
  next: string | null;
}

export interface Scope {
  /** Empty: all files. */
  files: string[];
  official: boolean;
}

export interface Asked {
  question: string;
  /** The question together with the words that a law would use. */
  words: string;
  /** The meaning of `words` and of the question alone. Empty when the models are out of units: then words have to do. */
  vectors: string[];
}

/** "Article 3.18" or "Annex II" in a question. Whoever names a place wants to read exactly that. */
const PLACE =
  /\b(article|section|annex|appendix|chapter|part|schedule|rule|regulation|note|paragraph|para)\s+(\d+[\w.-]*\w|\d+|[ivxlc]+\b(?!\s+(?:have|has|need|must|can|may|should|do|am|want|sell|send|export|import|buy|make|get|pay)\b))/gi;

/** As a pattern for PostgreSQL that finds the place in a heading, but not "Article 3.1" in "Article 3.18". */
function namedPlaces(question: string): string {
  const places = Array.from(question.matchAll(PLACE), ([, kind = "", number = ""]) =>
    /^para/i.test(kind) ? number : `${kind} ${number}`,
  );
  const patterns = places.map((place) => place.toLowerCase().replace(/[.]/g, "\\."));
  return patterns.length > 0 ? `(^|\\W)(${patterns.join("|")})(?![.-]?\\w)` : "";
}

export async function search(
  db: Database,
  person: string,
  { question, words, vectors: [ofWords = "", ofQuestion = ""] }: Asked,
  { files, official }: Scope,
): Promise<Hit[]> {
  const place = namedPlaces(question);
  return db.rows<Hit>(
    person,
    sql`WITH asked AS (
        -- The words of the law find most. The question alone still finds the right place when those words are wrong.
        SELECT * FROM (VALUES (1, ${words}, nullif(${ofWords}, '')::halfvec),
          (2, ${question}, nullif(${ofQuestion}, '')::halfvec)) AS texts (number, words, meaning)
      ), scope AS (
        SELECT id, name, url FROM files WHERE status = 'ready' AND (
          (owner_id = me() AND (cardinality(${files}::uuid[]) = 0 OR id = ANY (${files}::uuid[])))
          OR (owner_id IS NULL AND ${official}::boolean))
      ), by_words AS (
        SELECT found.* FROM asked, search_words(asked.words, ARRAY(SELECT id FROM scope), ${CANDIDATES}) AS found
      ), by_meaning AS (
        SELECT found.* FROM asked, LATERAL (
          SELECT p.file_id, p.position,
            row_number() OVER (ORDER BY p.meaning <=> asked.meaning, p.file_id, p.position) AS place
          FROM file_passages p WHERE asked.meaning IS NOT NULL AND p.file_id IN (SELECT id FROM scope)
          ORDER BY place LIMIT ${CANDIDATES}) AS found
      ), by_name AS (
        SELECT p.file_id, p.position FROM file_passages p, asked
        WHERE asked.number = 1 AND ${place} <> '' AND lower(p.heading) ~ ${place} AND p.file_id IN (SELECT id FROM scope)
        ORDER BY p.meaning <=> asked.meaning, p.file_id, p.position LIMIT ${NAMED}
      ), best AS (
        -- Reciprocal rank fusion: a passage that several searches like comes first.
        SELECT file_id, position, sum(score) AS score, bool_or(is_named) AS is_named
        FROM (SELECT file_id, position, 1.0 / (60 + place) AS score, false AS is_named FROM by_words
          UNION ALL SELECT file_id, position, 1.0 / (60 + place), false FROM by_meaning
          UNION ALL SELECT file_id, position, 1, true FROM by_name) AS found
        GROUP BY file_id, position ORDER BY score DESC, file_id, position LIMIT ${SORTED}
      )
      SELECT p.file_id, scope.name AS file_name, p.page, p.heading, p.text, p.boxes, p.scanned, best.is_named,
        scope.url || p.place AS url, left(following.text, 400) AS next
      FROM best JOIN file_passages p USING (file_id, position) JOIN scope ON scope.id = p.file_id
        LEFT JOIN file_passages following ON following.file_id = p.file_id AND following.position = p.position + 1
      ORDER BY best.score DESC, p.file_id, p.position`,
  );
}

/** The places in the list of the passages that the writer would take, the best one first. */
async function choose(models: Models, question: string, hits: Hit[]): Promise<number[]> {
  const { text } = await models.write(choosingMessages(question, hits), LONGEST_CHOICE);
  const chosen = Array.from(text.matchAll(/\d+/g), ([number]) => Number(number) - 1);
  return [...new Set(chosen)].filter((place) => place >= 0 && place < hits.length);
}

/**
 * Three opinions are better than one, so three orders count: that of the search, that of the sorting model, and the choice of
 * the writer. The sorting model reads every word of a passage but knows little. The writer knows what a question is about, but
 * sees only how a passage begins. If one of them does not answer, the others are good enough.
 */
export async function sortHits(
  models: Models,
  { question, words }: Pick<Asked, "question" | "words">,
  hits: Hit[],
): Promise<Hit[]> {
  if (hits.length <= 1) return hits;
  const opinion = (name: string, order: Promise<number[]>) =>
    order.catch((error): number[] => {
      console.warn(`${name}_failed ${error}`);
      return [];
    });
  const texts = hits.map(({ heading, text }) => `${heading}\n${text}`);
  const orders = await Promise.all([
    opinion("sorting", models.sort(words, texts, hits.length)),
    opinion("choosing", choose(models, question, hits.slice(0, LOOKED_AT))),
  ]);
  const places = orders.map((order) => new Map(order.map((hit, place) => [hit, place])));
  // Reciprocal ranks: the first places of each order count much, and the difference between 20 and 30 hardly.
  const score = (hit: Hit, index: number) =>
    places.reduce(
      (sum, place) => sum + 1 / (5 + (place.get(index) ?? Number.POSITIVE_INFINITY)),
      Number(hit.is_named) + 1 / (5 + index),
    );
  const sorted = hits
    .map((hit, index) => ({ hit, score: score(hit, index) }))
    .sort((a, b) => b.score - a.score)
    .map(({ hit }) => hit);
  const seen = new Map<string, number>();
  const isRoom = ({ file_id, heading, is_named }: Hit) => {
    const count = (seen.get(file_id + heading) ?? 0) + 1;
    seen.set(file_id + heading, count);
    const most = /^(?:annex|appendix)\b/i.test(heading) ? OF_ONE_ANNEX : OF_ONE_ARTICLE;
    return is_named || heading === "" || count <= most;
  };
  return sorted.filter(isRoom).slice(0, BEST);
}
