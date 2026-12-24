# 8. PostgreSQL is the only store, also for search

Status: accepted, 21 December 2026

## Context

Stage 1 keeps the search index in memory (FAISS or Chroma) next to an SQLite file. With several containers, each one would
hold its own copy. The usual answer is a search server plus a vector database plus a message queue: three more services to
run, back up and pay for.

## Decision

PostgreSQL 17 with the `pgvector` and `pg_trgm` extensions does all of it:

| Need | How |
| --- | --- |
| Search by words | BM25, written in SQL over a table of word counts |
| Search by meaning | `pgvector` with an HNSW index, one partial index per kind of document |
| Join both | Reciprocal rank fusion, in the same statement ([hybrid.sql](../../services/api/src/niryat_api/search/hybrid.sql)) |
| Typing mistakes | The closest known word by trigrams, before any search starts |
| Background jobs | A table, read with `FOR UPDATE SKIP LOCKED` |
| Paused conversations | LangGraph's checkpoint tables |

## Consequences

- One connection string, one backup, one bill. The same code runs on Lakebase, Neon or RDS in stage 3.
- Memory and PostgreSQL give the same results. The complete API test suite runs on both.
- BM25 in SQL is fine for our 12,000 short texts. For millions of documents a search engine would be the better tool.
- `similar` is a reserved word, statistics are missing after a bulk load (`ANALYZE`), and `INSERT` is slow for vectors
  (`COPY`): three things we learned on the way.
