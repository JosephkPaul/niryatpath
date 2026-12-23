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
- Evaluation with 75 questions and a quality gate.
- Web app in English and Hindi, tested in a browser for journeys and accessibility.
- One command that builds and starts everything: `run.cmd`.
- The conversation is the start page and needs no account. The assistant shows its work, keeps the facts of the case, and asks
  one question at a time, with answers to tap, only when the answer can change the result.
- Voice input, and reading of invoices and photos, with open models on the own computer.
- Tamil in the whole app, next to English and Hindi.
- The official documents (agreement, EU laws, Indian rules) are searched and cited by article, and open at the cited page.
  They are stored once for all stages, like the models.
- Answers for people who sell services: no customs duty, what the agreement offers IT services, staff at a client in the EU,
  VAT and personal data, with the articles of the agreement.
- Notes for beginners: first steps, finding buyers, getting paid, the papers of a shipment, and importing from the EU.

### Changed

- The app opens as one screen with the assistant. All other pages are behind one link, "More tools".
- Words that nobody understands are no longer called off topic, and words that fit several products say so.
- The local model for answers is Gemma 4 E4B instead of Qwen 2.5 7B. It also hears and reads documents.
- `scripts/dev.ps1` finds Ollama and its models by itself.

### Fixed

- The start script no longer rebuilds the rules engine at every start.

- Today's GSP duties: 427 tariff lines keep an older, lower rate (Article 7(3) of Regulation 978/2012), and rates up to 1 %
  are not charged. For 381 more lines the older rate is uncertain, so the app asks the user to check TARIC.
