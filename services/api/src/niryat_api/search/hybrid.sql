-- Hybrid search in one statement: BM25 over our own word index, the nearest vectors from pgvector, and
-- reciprocal rank fusion. The local version does the same in Python (lexical.py, vectors.py, sources.py).
--
-- {kind} is 'products' or 'passages'. It is written into the text instead of being a parameter, because
-- PostgreSQL can only use a partial index if it sees the value while planning.
WITH words AS (
    -- A word that we do not know is replaced by the most similar one: "turmric" finds "turmeric".
    SELECT
        coalesce(exact.word, closest.word) AS word,
        coalesce(exact.documents, closest.documents) AS documents
    FROM unnest(CAST(:words AS text[])) AS asked (word)
    LEFT JOIN search_terms AS exact ON exact.kind = '{kind}' AND exact.word = asked.word
    LEFT JOIN LATERAL (
        SELECT term.word, term.documents
        FROM search_terms AS term
        WHERE exact.word IS NULL
            AND term.kind = '{kind}'
            AND asked.word !~ '^[0-9]+$'
            AND term.word % asked.word                                                   -- uses the trigram index
            AND levenshtein(term.word, asked.word) <= length(asked.word) / 6             -- 1 mistake from 6 letters on
        ORDER BY similarity(term.word, asked.word) DESC, term.word
        LIMIT 1
    ) AS closest ON true
),
corpus AS (
    SELECT count(*) AS documents, greatest(avg(length), 1) AS average_length
    FROM search_documents
    WHERE kind = '{kind}'
),
scored AS (
    SELECT
        posting.id,
        sum(
            ln(1 + (corpus.documents - words.documents + 0.5) / (words.documents + 0.5))  -- rare words count more
            * posting.count * 2.2
            / (posting.count + 1.2 * (0.25 + 0.75 * document.length / corpus.average_length))
        ) AS score
    FROM words
    INNER JOIN search_postings AS posting ON posting.kind = '{kind}' AND posting.word = words.word
    INNER JOIN search_documents AS document ON document.kind = posting.kind AND document.id = posting.id
    CROSS JOIN corpus
    GROUP BY posting.id
),
lexical AS (
    SELECT id, row_number() OVER (ORDER BY score DESC, id COLLATE "C") AS position
    FROM scored
    ORDER BY position
    LIMIT :limit
),
dense AS (
    SELECT id, row_number() OVER (ORDER BY distance, id COLLATE "C") AS position
    FROM (
        SELECT id, embedding <=> CAST(:embedding AS vector) AS distance
        FROM search_documents
        WHERE kind = '{kind}'
        ORDER BY embedding <=> CAST(:embedding AS vector)                                 -- uses the HNSW index
        LIMIT :limit
    ) AS nearest
)
SELECT
    id,
    CAST(coalesce(1.0 / (60 + lexical.position), 0) + coalesce(1.0 / (60 + dense.position), 0) AS float) AS score,
    lexical.position AS lexical_rank,
    dense.position AS dense_rank
FROM lexical
FULL OUTER JOIN dense USING (id)
ORDER BY score DESC, id COLLATE "C"
LIMIT :limit
