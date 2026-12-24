# 11. One lakehouse package, with and without Databricks

Status: accepted, 21 December 2026

## Context

Databricks is the main platform to learn here, and stage 2 must run without any paid product. Two separate pipelines would
double the work and drift apart.

## Decision

`lakehouse/` is one package with three layers:

1. **Shared:** typed transformations (`transforms.py`), quality rules (`quality.py`) and the SQL of the gold tables
   (`data/sql`). They know nothing about how they are run.
2. **Open source** (`open_source.py`, `history.py`): Spark 4.3 and Delta Lake 4.5 in Docker.
3. **Databricks** (`pipelines/`, `resources/`): a declarative pipeline, jobs and governance as a bundle.

| Task | Databricks | Open source, written by hand |
| --- | --- | --- |
| New files | Auto Loader | File stream with a checkpoint |
| Quality rules | Expectations | A column with the broken rules, and a quarantine table |
| Newest version of a row | `AUTO CDC`, type 1 | `MERGE` |
| History of a row | `AUTO CDC FROM SNAPSHOT`, type 2 | `MERGE` with a second source row per change |
| Order of the steps | Found by the pipeline | A list in Python |

## Consequences

- Writing the right column first shows what the middle one does for you. The labs use that.
- Tests compare the gold tables of Spark with those of DuckDB, value by value. That found three real problems: averages that
  end in 5 are rounded differently by each engine (now rounded as `DECIMAL`), Spark's file stream silently skips files that
  are a week older than the newest one (now `maxFileAge`), and the defaults for a cluster made the run almost twice as long.
