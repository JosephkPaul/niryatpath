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

### Fixed

- Today's GSP duties: 427 tariff lines keep an older, lower rate (Article 7(3) of Regulation 978/2012), and rates up to 1 %
  are not charged. For 381 more lines the older rate is uncertain, so the app asks the user to check TARIC.
- Averages that end in 5 are now rounded the same way by every engine. Some duties of products changed by 0.01 points.
- Personal identifiers are removed before the assistant starts, so they cannot reach a trace.
- A country that sells nothing of a product to the EU is no longer named as its strongest rival (one product: 030496).
