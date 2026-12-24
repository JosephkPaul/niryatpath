# Labs: Databricks at a professional level

Twelve notebooks, built on the data of this project. Each one explains an idea, shows it on real tables, and then gives you work: cells with `YOUR TURN`, followed by a
`CHECK` that tells you if you are right. The solutions are in `solutions/`. Try for at least 20 minutes before you open them.

CI runs every lab on open-source Spark, with an empty exercise (the check must fail) and with the solution (the check must pass). So the checks are strict, and the solutions work.
Cells marked `ONLY ON DATABRICKS` cannot run there. They follow the documentation, but nobody has run them in a workspace yet. If one fails, that is your first pull request.

| Lab | Topic | Parts of the exam "Data Engineer Professional" | Read in this project |
|---|---|---|---|
| 1 | Delta Lake | Developing code, transformation, performance | `history.py` |
| 2 | Auto Loader and COPY INTO | Ingestion | `pipelines/bronze.py` |
| 3 | PySpark | Developing code, transformation | `transforms.py` |
| 4 | Advanced SQL | Developing code, transformation | `data/sql/*.sql` |
| 5 | Structured Streaming | Developing code, ingestion | `open_source.py` |
| 6 | Declarative pipelines | Quality, debugging and deploying | `pipelines/silver.py` |
| 7 | Data modelling | Data modelling | `pipelines/assistant.sql`, `sql/metrics.sql` |
| 8 | Performance | Cost and performance | `sql/costs.sql` |
| 9 | Governance and sharing | Security, governance, sharing and federation | `jobs/protect_people.py` |
| 10 | Jobs and deployment | Debugging and deploying | `databricks.yml`, `resources/` |
| 11 | Monitoring and cost | Monitoring and alerting, cost | `resources/analytics.yml` |
| 12 | Search, agents and evaluation | (Generative AI Engineer) | `jobs/evaluate.py` |

The exam has ten parts. The heaviest are developing code (22 %) and cost and performance (13 %), then transformation, monitoring, security, and debugging and deploying with 10 % each
([Databricks, December 2026](https://www.databricks.com/learn/certification/data-engineer-professional)).

## Start with the Free Edition

The [Free Edition](https://docs.databricks.com/aws/en/getting-started/free-edition) costs nothing and needs no credit card. It is for learning only, not for commercial use. It has serverless compute, one small
SQL warehouse, one pipeline at a time and up to five job tasks at once. This bundle fits into that.

1. Create the account, and install the [Databricks CLI](https://docs.databricks.com/aws/en/dev-tools/cli/install) and [uv](https://docs.astral.sh/uv/).
2. Sign in. The browser opens, and no password lands in a file:

   ```
   databricks auth login --host https://<your workspace>.cloud.databricks.com
   ```

3. Deploy your own copy. All names start with `dev_<your name>`:

   ```
   cd lakehouse
   databricks bundle deploy
   ```

   The first time it ends with an error for `genie_agents.trade_deal`, because the tables of the agent do not exist yet. Everything else is there.

4. Make the input files and send them to your volume. The first command prints the second one:

   ```
   uv run --package niryat-lakehouse niryat-lakehouse landing ../var/landing
   databricks fs cp -r ../var/landing dbfs:/Volumes/workspace/dev_<your name>_bronze/landing --overwrite
   ```

   The texts of the agreement and the laws come from the shared folder (`tradecore library fetch` and `build`). Without it, these two tables stay empty.
   The official PDF files are for reading in the workspace:

   ```
   uv run --package niryat-lakehouse --extra documents niryat-lakehouse documents ../var/documents
   databricks fs cp -r ../var/documents dbfs:/Volumes/workspace/dev_<your name>_gold/documents --overwrite
   ```

5. Run the job, and then the functions, metrics and rights:

   ```
   databricks bundle run refresh
   databricks bundle run govern
   ```

   `govern` can hide the references to persons with a policy. This needs a tag that an admin of the account creates once (see `jobs/protect_people.py`), so your own copy, where all persons are
   invented, leaves the policy out (`privacy_policy` in `databricks.yml`).

6. Build the search in the notes and in the official texts, and then the Genie agent. A new search endpoint can take half an hour:

   ```
   databricks bundle run search
   databricks bundle deploy
   ```

7. Open the folder of the bundle in your workspace (`databricks bundle summary` prints the address), then `files/labs/01_delta_lake`. The first cell installs the two packages of this project, which the bundle
   has uploaded with the notebooks.

Without an account you can still do most of the work: `docker compose --profile lakehouse run --rm spark-tests` in `infra/compose` runs everything on open-source Spark.

## A plan for eight weeks

| Week | Labs | A piece of real work in this repository |
|---|---|---|
| 1 | 3, 4 | Read `data/sql/04_trade_position.sql`. Add the average growth of the last three years to `trade_position`, with a test. |
| 2 | 1, 2 | Load your own CSV file through a new feed, with rules and a quarantine table. |
| 3 | 5, 6 | Finish the price list of lab 6 as a pull request. |
| 4 | 7 | Add `dim_product` with English and Hindi names, and use it in the dashboard. |
| 5 | 8, 11 | Find the slowest query with the query profile and make it twice as fast. Write down both numbers. |
| 6 | 9 | Add a row filter: a state officer sees only exporters of their own state. |
| 7 | 10 | Set up `staging`, OpenID Connect and the release workflow for your workspace. |
| 8 | 12 | Compare AI Search with PostgreSQL on `evals/questions.yaml`, and write an ADR about the result. |
