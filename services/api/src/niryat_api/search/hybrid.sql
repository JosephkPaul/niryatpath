-- Hybrid search in one statement: BM25 over our own word index, the nearest vectors from pgvector, and
-- reciprocal rank fusion. The local version does the same in Python (lexical.py, vectors.py, sources.py).
--
-- {kind} is 'products' or 'passages'. It is written into the text instead of being a parameter, because
-- PostgreSQL can only use a partial index if it sees the value while planning.
WITH corpus AS (
    SELECT count(*) AS documents, greatest(avg(length), 1) AS average_length
    FROM search_documents
    WHERE kind = '{kind}'
),
words AS (  -- every word once, so that a repeated word does not read its long list of documents again
    SELECT
        term.word,
        count(*) * ln(1 + (corpus.documents - term.documents + 0.5) / (term.documents + 0.5)) AS weight  -- rare is more
    FROM unnest(CAST(:words AS text[])) AS asked (word)
    INNER JOIN search_terms AS term ON term.kind = '{kind}' AND term.word = asked.word
    CROSS JOIN corpus
    GROUP BY term.word, term.documents, corpus.documents
),
scored AS (
    SELECT
        posting.id,
        sum(
            words.weight * posting.count * 2.2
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
    WHERE distance IS NOT NULL                                                            -- without a vector: words alone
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
