# 12. Everything on Databricks is code

Status: accepted, 22 December 2026

## Context

A lakehouse that people build by clicking cannot be reviewed, copied or rolled back. We also want to practise the platform the way professional teams use it, on the free edition first and
without paying for idle computers later.

## Decision

- **One bundle.** `lakehouse/databricks.yml` and `resources/` describe schemas, volumes, the pipeline, jobs, the alert, the dashboard and the app. There are three targets: `dev` (your own copy with your
  name in front), `staging` and `prod`.
- **Declarative pipeline, plain functions.** The files in `pipelines/` only connect tables. The logic lives in `src/niryat_lakehouse`, so tests can run it without Databricks.
- **Broken rows go away before the merge.** If a rule were attached to the target of AUTO CDC, a broken new version would still replace a good old one. So a checked view comes first, and
  broken rows land in a quarantine table with their reasons.
- **Files start the work.** A file arrival trigger starts the job. Nothing runs by the clock.
- **The way back to the app is a pull request.** The job writes the gold tables as files. A GitHub workflow opens a pull request with them. The numbers that exporters see never change without a review and without tests.
- **Things that cost money every hour are apart.** AI Search has its own job that also removes the endpoint. It never runs by itself.
- **Personal data is masked for everybody except the pipeline.** A tag on the column and one policy do that for all present and future tables.

## Alternatives

| Alternative | Why not |
|---|---|
| Notebooks and manual jobs | No review, no copy for each person, hard to test |
| Terraform for everything | Good for workspaces and permissions, but slower for daily work on pipelines and jobs. The bundle uses the same API |
| Lakebase synced tables for the way back | Fast, but a wrong number would be live in seconds. It is an exercise in the labs |
| Continuous pipeline | The sources change a few times a year |

## Consequences

- Tests check the bundle with the real Databricks CLI against a pretend workspace. This finds wrong names, wrong types and missing files. It cannot prove that the workspace accepts everything, so the first
  deployment to a real workspace needs a person who watches it.
- The labs run in CI on open-source Spark. Cells that only Databricks understands are marked and skipped there.
