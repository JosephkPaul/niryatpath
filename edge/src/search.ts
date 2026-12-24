/** Finds the passages for a question: by words, by meaning, and then sorted by a model that reads both together. */

import type { Box } from "../../web/src/files/contract.ts";
import { type Database, sql } from "./db.ts";
import type { Models } from "./models.ts";

/** Candidates from each of the two searches, and how many of them the sorting model reads. */
const CANDIDATES = 30;
const SORTED = 20;
/** What the writer gets. */
const BEST = 8;

export interface Hit {
  file_id: string;
  file_name: string;
  page: number;
  heading: string;
  text: string;
  boxes: Box[];
  scanned: boolean;
  url: string;
  /** The start of the following passage, for a sentence that goes on behind the end of a page. */
  next: string | null;
}

export interface Scope {
  /** Empty: all files. */
  files: string[];
  official: boolean;
}

/** `vector` is empty when the models are out of units. Then words alone have to do. */
export async function search(
  db: Database,
  person: string,
  question: string,
  vector: string,
  { files, official }: Scope,
): Promise<Hit[]> {
  return db.rows<Hit>(
    person,
    sql`WITH asked AS (
        -- The words of the question, any of them: 'late' | 'claim'. All of them together would find almost nothing.
        SELECT replace(plainto_tsquery('english', ${question})::text, '&', '|')::tsquery AS words,
          nullif(${vector}, '')::halfvec AS meaning
      ), scope AS (
        SELECT id, name, url FROM files WHERE status = 'ready' AND (
          (owner_id = me() AND (cardinality(${files}::uuid[]) = 0 OR id = ANY (${files}::uuid[])))
          OR (owner_id IS NULL AND ${official}::boolean))
      ), by_words AS (
        SELECT p.file_id, p.position,
          row_number() OVER (ORDER BY ts_rank_cd(p.words, asked.words, 1) DESC, p.file_id, p.position) AS place
        FROM file_passages p, asked WHERE p.words @@ asked.words AND p.file_id IN (SELECT id FROM scope)
        ORDER BY place LIMIT ${CANDIDATES}
      ), by_meaning AS (
        SELECT p.file_id, p.position,
          row_number() OVER (ORDER BY p.meaning <=> asked.meaning, p.file_id, p.position) AS place
        FROM file_passages p, asked WHERE asked.meaning IS NOT NULL AND p.file_id IN (SELECT id FROM scope)
        ORDER BY place LIMIT ${CANDIDATES}
      ), best AS (
        -- Reciprocal rank fusion: a passage that both searches like comes first.
        SELECT file_id, position, sum(1.0 / (60 + place)) AS score
        FROM (SELECT * FROM by_words UNION ALL SELECT * FROM by_meaning) AS found
        GROUP BY file_id, position ORDER BY score DESC, file_id, position LIMIT ${SORTED}
      )
      SELECT p.file_id, scope.name AS file_name, p.page, p.heading, p.text, p.boxes, p.scanned,
        replace(scope.url, '{page}', p.page::text) AS url, left(following.text, 400) AS next
      FROM best JOIN file_passages p USING (file_id, position) JOIN scope ON scope.id = p.file_id
        LEFT JOIN file_passages following ON following.file_id = p.file_id AND following.position = p.position + 1
      ORDER BY best.score DESC, p.file_id, p.position`,
  );
}

/** If the sorting model does not answer, the order of the search is good enough. */
export async function sortHits(models: Models, question: string, hits: Hit[]): Promise<Hit[]> {
  if (hits.length <= 1) return hits;
  try {
    const order = await models.sort(
      question,
      hits.map(({ heading, text }) => `${heading}\n${text}`),
      BEST,
    );
    const sorted = order.map((place) => hits[place]).filter((hit) => hit !== undefined);
    if (sorted.length > 0) return sorted.slice(0, BEST);
  } catch (error) {
    console.warn("sorting_failed", String(error));
  }
  return hits.slice(0, BEST);
}
