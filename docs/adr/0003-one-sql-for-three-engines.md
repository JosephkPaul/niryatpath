# 3. One set of SQL files for DuckDB, Spark and Databricks

Status: accepted, 21 December 2026

## Context

The analytical tables must be built on a laptop, in Docker and on Databricks. Three copies of the same logic would drift apart.

## Decision

The SQL in `data/sql` is written in the Databricks dialect. Databricks and Spark run it as it is. DuckDB runs it after `sqlglot`
translates it. Parsing the treaty stays in Python and is packaged as a wheel that all engines import.

## Consequences

- Queries avoid features that `sqlglot` cannot translate. Databricks-only features such as metric views, `MERGE` and
  streaming live in `lakehouse/` (see [ADR 11](0011-lakehouse-with-and-without-databricks.md)).
- A parity test compares results between engines. The first one found a real bug: 5.7 % x 5/6 is 4.75 % and must round to
  4.8 %, but floating point gave 4.7 %. Duties are now computed with exact fractions and integer division.
