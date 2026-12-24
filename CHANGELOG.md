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

### Fixed

- Today's GSP duties: 427 tariff lines keep an older, lower rate (Article 7(3) of Regulation 978/2012), and rates up to 1 %
  are not charged. For 381 more lines the older rate is uncertain, so the app asks the user to check TARIC.
