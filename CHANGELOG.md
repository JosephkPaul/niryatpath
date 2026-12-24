# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions
follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Parsers for the EU and Indian tariff schedules and the product-specific origin rules of the India-EU FTA.
- Duty staging, GSP rates, savings calculator and EU compliance checklist.
- Analytical tables that rank export opportunities.
- Curated knowledge notes with sources.
- Rules engine in Java: origin checks with reasons and next steps, landed cost with VAT.
- REST API with accounts, saved products, Statements on Origin and export plans.
- Assistant in English and Hindi that checks its own numbers and asks before it saves a legal document.
- Export plans by a CrewAI crew, an MCP server and an agent loop, all with the same tools.
- Evaluation with 48 questions and a quality gate.
- Web app in English and Hindi, tested in a browser for journeys and accessibility.
- One command that builds and starts everything: `scripts/dev.ps1`.
- Container images and an open-source stack with one command: `scripts/stack.ps1`.
- Search inside PostgreSQL: BM25 in SQL, vectors with `pgvector`, and repair of typing mistakes before every search.
- A daily look at official sources. Staff decide which news exporters see.
- Back office (Django) with reviews that become evaluation questions, checks of notes, and a cost report.
- Analyst console (Streamlit) with markets, a search laboratory and evaluation results.
- Dashboards and alerts (Prometheus, Grafana) and traces of the assistant (MLflow).
- Lakehouse on open-source Spark and Delta Lake: streaming ingestion, quarantine, history with `MERGE`, and gold tables from
  the same SQL as DuckDB.
- The same lakehouse on Databricks, as a bundle: declarative pipeline, jobs, functions for agents, metric view, masks for
  personal data, dashboard, cost alert, AI Search, evaluation and the console as an app.
- Twelve labs with exercises, checks and solutions for the exam "Data Engineer Professional". CI runs them.
- Workflows that release the lakehouse without stored passwords, and that bring new numbers back as a pull request.
- The cloud version on AWS as code: Lambda for the API, the tasks and the rules engine, CloudFront, a queue, alarms and a
  monthly budget. It runs on a laptop in Amazon's emulator, and CI does that too.
- A release workflow for AWS without stored keys: plan first, change only when a person says so, go back if the smoke test fails.
- A daily budget for language models over all users. After that, rules and templates answer.
- Claude on Bedrock and on Databricks, with sign-ins that renew themselves.
- A load test with 100 exporters, and a cost guide.
- Old limits, cached answers and states of the assistant are deleted once a day.

### Changed

- Limits for signing in are counted in the database, so all instances share them, and behind a proxy they use the address of
  the visitor.
- The lakehouse release continues to production only when a person asks for it.
- The search models use one core per question, and the model that sorts the notes is a compressed form of the same model. A
  question needs less than half of the computing time.

### Fixed

- A fresh checkout can deploy the Databricks bundle: the folder that the CLI looks for is now in git.
- Questions that arrive at the same moment no longer block each other. Each one kept a database connection while it waited
  for a second one, and ten of them held all there were.
- A shared answer never belongs to a question about another amount or currency. An answer that breaks off in the middle is
  not shown as a complete one, and a slow model no longer costs the visitor the answer.
- The question for approval of a statement comes after its state is stored. Before, a quick decision could find nothing to approve.
- A plan that stops its function every time is given up after three attempts, and the owner gets a mail about failed plans.
- Phone numbers that start with 0 are removed too, titles of conversations contain no identifiers, and deleting an account also
  deletes the states of the assistant. The log contains no values of a database statement.
- The release for AWS knows its region, can go back to an older version after a change of the database, keeps the images that
  are in use, and goes back when somebody stops it. `SNAP_START` costs the same after every release.
- A busy rules engine is asked again, and its alarm sees errors.
- Today's GSP duties: 427 tariff lines keep an older, lower rate (Article 7(3) of Regulation 978/2012), and rates up to 1 %
  are not charged. For 381 more lines the older rate is uncertain, so the app asks the user to check TARIC.
- Averages that end in 5 are now rounded the same way by every engine. Some duties of products changed by 0.01 points.
- Personal identifiers are removed before the assistant starts, so they cannot reach a trace.
- A country that sells nothing of a product to the EU is no longer named as its strongest rival (one product: 030496).
