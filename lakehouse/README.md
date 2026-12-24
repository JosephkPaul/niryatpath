# The lakehouse

It turns the official files (tariff schedules and text of the agreement, EU laws, EU trade statistics) and the events of the app into tables that people and programs can use. The same code
runs in two places:

| | Open-source Spark in Docker | Databricks |
|---|---|---|
| New files | file stream with a checkpoint | Auto Loader |
| Rules | filters (`quality.py`) | expectations with the same rules |
| Newest version of a row | MERGE (`history.py`) | AUTO CDC |
| History of exporters | MERGE, type 2 | AUTO CDC from snapshots |
| Order of the steps | a loop (`open_source.py`) | Lakeflow finds it out |
| SQL for the gold tables | `data/sql/*.sql` | the same files |

`tests/test_pipeline.py` runs the real pipeline files on open-source Spark, with a small stand-in for the Lakeflow runtime, and compares every table with the open-source run.
`tests/test_spark.py` compares the gold tables with the files that the app reads, which DuckDB made from the same SQL.

```mermaid
flowchart LR
  files[Files in the landing volume] --> bronze[bronze<br/>as it arrived]
  bronze --> silver[silver<br/>typed, checked, newest]
  bronze -. broken rows .-> quarantine[quarantine<br/>with the reasons]
  silver --> gold[gold<br/>duties, markets, usage]
  gold --> dashboard[Dashboard, console, Genie]
  gold --> tools[Functions as tools for agents]
  gold --> pr[Pull request with new marts] --> app[The app]
  silver --> index[AI Search indexes of the notes<br/>and the official texts]
  index --> tools
  gold --> agent[Genie agent]
  tools --> agent
```

## Folders

| Folder | What it holds |
|---|---|
| `src/niryat_lakehouse` | the logic: feeds, rules, transformations, history |
| `pipelines` | the declarative pipeline: `bronze.py`, `silver.py`, `gold.py`, `assistant.sql` |
| `databricks.yml`, `resources` | everything on Databricks as code: schemas, volumes, jobs, alert, dashboard, app, Genie agent |
| `jobs` | small programs that a job runs: export, search indexes, evaluation, privacy, rights of the console |
| `sql` | quality check, functions, metric view, cost query |
| `dashboards` | a script that writes the dashboard file |
| `labs` | [twelve lessons with exercises](labs/README.md) |
| `tests` | tests on Spark, and a pretend workspace that checks the bundle without an account |

## The official texts

The agreement and the EU laws arrive as a feed of their own, one file per document with its articles and annexes. Only documents that
[data/library/india-eu.yaml](../data/library/india-eu.yaml) allows us to search are written. A list says what must arrive, and `silver.library_check` compares: every article and annex is there, every passage
has a document, a place and a text, and none is there twice. If something is missing, the run stops. `gold.library` holds the result with a link to the official place of each passage.
When a document changes, its old text disappears from this table.

The PDF files themselves go to the volume `documents`, for people, and for Genie where a workspace lets it read volumes.

## Run it without Databricks

```
docker compose --project-directory infra/compose --profile lakehouse run --rm spark
docker compose --project-directory infra/compose --profile lakehouse run --rm --build spark-tests
```

## Run it on Databricks

[labs/README.md](labs/README.md) shows every step for the Free Edition. In short:

```
cd lakehouse
databricks auth login --host https://<your workspace>
databricks bundle deploy          # makes everything but the Genie agent, which needs the tables
databricks bundle run refresh     # after the input files are in the volume
databricks bundle run govern
databricks bundle run search
databricks bundle deploy          # now also the Genie agent
```

The Genie agent "EU-India trade deal" (`resources/genie.yml`) answers questions in plain English. It takes duties and trade numbers from the gold tables, and rules from the official texts with the
function `find_in_documents`, which returns the text, the article, the page and a link. Only you can open it.

**What ran on Databricks:** in December 2026 the target `dev` was deployed to a real workspace (Free Edition). The pipeline, its checks, the event log query, the export, the functions, the metric view,
the dashboard, the console, AI Search, the evaluation and the Genie agent work there. The gold tables have the same numbers as the files in `data/marts`.

**What nobody has tested yet:**

- The targets `staging` and `prod`, with their grants and the release workflow. They only pass `validate` and `plan` against a pretend workspace.
- The policy that hides the references to persons. It needs a tag that an admin of the account creates, so `dev` leaves it out. All persons there are invented.
- PDF files as a source of the Genie agent. The workspace refused them ("Volumes are not available in this workspace"), so the agent reads the same texts from `gold.library`.

## What it costs

Nothing on the Free Edition (for learning only). On a paid workspace everything here is serverless and runs only when files arrive. Three habits keep it cheap: the pipeline is triggered and not
continuous, jobs use the performance target `STANDARD`, and the AI Search endpoint exists only while you use it (`databricks bundle run search --params remove=true` deletes it). An alert watches the cost of 7 days, and `sql/costs.sql` shows where it goes.
