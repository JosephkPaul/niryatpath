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
- A page for the operator of the live version that shows what is used and left of every free service.
- One command for the checks of the local version: `check.cmd`.
- Container images and an open-source stack with one command: `scripts/stack.ps1`.
- Search inside PostgreSQL: BM25 in SQL, vectors with `pgvector`, and repair of typing mistakes before every search.
- A daily look at official sources. Staff decide which news exporters see.
- Back office (Django) with reviews that become evaluation questions, checks of notes, and a cost report.
- Analyst console (Streamlit) with markets, a search laboratory and evaluation results.
- Dashboards and alerts (Prometheus, Grafana) and traces of the assistant (MLflow).
- Lakehouse on open-source Spark and Delta Lake: streaming ingestion, quarantine, history with `MERGE`, and gold tables from
  the same SQL as DuckDB.
- The same lakehouse on Databricks, as a bundle: declarative pipeline, jobs, functions for agents, metric view, masks for
  personal data, dashboard, cost alert, AI Search, evaluation and the console as an app. The target `dev` ran in a real
  workspace.
- The official texts of the agreement and the EU laws in the lakehouse, with checks that nothing is missing, and a Genie agent
  that answers from them and from the duty and market tables.
- Twelve labs with exercises, checks and solutions for the exam "Data Engineer Professional". CI runs them.
- Workflows that release the lakehouse without stored passwords, and that bring new numbers back as a pull request.
- The cloud version on AWS as code: Lambda for the API, the tasks and the rules engine, CloudFront, a queue, alarms and a
  monthly budget. It runs on a laptop in Amazon's emulator, and CI does that too.
- A release workflow for AWS without stored keys: plan first, change only when a person says so, go back if the smoke test fails.
- A daily budget for language models over all users. After that, rules and templates answer.
- The conversation is the start page and needs no account. The assistant shows its work, keeps the facts of the case, and asks
  one question at a time, with answers to tap, only when the answer can change the result.
- The assistant in Tamil, next to English and Hindi.
- Answers for people who sell services: no customs duty, what the agreement offers IT services, staff at a client in the EU,
  VAT and personal data, with the articles of the agreement.
- Notes for beginners: first steps, finding buyers, getting paid, the papers of a shipment, and importing from the EU.
- The interfaces for voice and for reading documents. They answer "not yet" in this version.
- The full text of the India-EU agreement, 34 EU laws and guidance pages as a source: 6,773 passages, one search over them and
  our notes, and citations that open the document at the article or page. Answers say which version of the text it is.
- The stack in Docker searches and shows the official texts too. It reads them from the shared folder.
- A page "Documents" that lists every official text behind the answers and opens our copy or the official website. The sources
  of our notes open at their article as well.
- An evaluation of the search in the official texts: `python -m niryat_api.evaluation.library`.
- Claude on Bedrock and on Databricks, with sign-ins that renew themselves.
- A load test with 100 exporters, and a cost guide.
- Old limits, cached answers and states of the assistant are deleted once a day.
- The live version on free plans (`edge/`): sign-in with a code by email, own PDFs with scans, answers that cite the page, and the
  page beside the answer with the passage marked. Every number of an answer has to stand in the passages that the model read.
- The agreement and the EU laws beside the PDFs of the users, so that one question can search both.
- Release of the live version with one command, and an encrypted backup every night. Every Sunday it is brought back into an empty
  database for practice, and a release stops if a model does not answer.
- 110 questions that measure the search with the models of the live version.
- Guardrails for texts that strangers wrote: invisible letters, orders to an AI and marks of the prompt no longer reach the model, an answer
  may name only contacts that its passages have, and people get a warning. 26 known attacks fail, and 2 of 11 new ones still work.
- An evaluation of the PDF chat with 35 questions, 37 attacks and 48 true and false sentences, and a test that plays recorded answers back.
- 74 security checks of the live app, property tests, mutation tests, a load test, random requests to the API, and four scanners in
  one script. `docs/testing.md` explains them, and `docs/threat-model.md` says what they are for.
- A release of the live version goes back by itself if the pages do not work.
- The live chat gives next steps, asks one question back and offers replies to tap. Advice stands in its own box, apart from the facts
  with their sources. It answers a greeting or a very wide wish, and explains its last answer in simpler words.
- Our guides for beginners (`data/knowledge`) beside the official texts, for questions that no law answers.
- A privacy page. A notice says that chats may be read to improve the app, never those that used a PDF of the person. Everybody can
  switch it off.

### Changed

- The live version searches with the question and with the words that a law would use, and checks numbers together with their
  units. When the texts do not answer a question, it says so and names the rules that come closest.
- Answers say when a law or the agreement is not in force yet.
- GitHub tests pull requests, and `main` only when somebody asks for it, because the free minutes are limited.
- The app opens as one screen with the assistant. All other pages, and the official news, are behind one link, "More tools".
- Words that nobody understands are no longer called off topic, and words that fit several products say so.
- The local model for answers is Gemma 4 E4B instead of Qwen 2.5 7B. A model on a laptop no longer writes export plans.
- `scripts/dev.ps1` finds Ollama and its models by itself.
- Limits for signing in are counted in the database, so all instances share them, and behind a proxy they use the address of
  the visitor.
- The lakehouse release continues to production only when a person asks for it.
- The search models use one core per question, and the model that sorts the notes is a compressed form of the same model. A
  question needs less than half of the computing time.

### Fixed

- Answers in the live chat appear while they are written. Before, each part came only when all of it was complete.
- The live chat no longer speaks of a deadline that is over as if it were still to come, and its advice guesses less often what somebody sells.
- The live chat tells the limit for dried and ground spices by their group, and no longer the one for the fresh root. Its search looks for the group too.
- The live chat names its sources in the answer to a follow-up question too.
- The live chat finds the rule for a class of goods, such as machinery, when a question names only a pump.
- A model that hangs is asked again after 5 seconds. Before, two of eight live answers took about a minute.
- A person could not be deleted from the live version if one answer quoted two of their files.
- The live version read requests of any size, also from people who had not signed in. Now 256 KB is the limit.
- In answers with a numbered list or a formula, a right sentence could get lost.
- One product with a price below 0.0001 made the list of saved products unreadable.
- The description of the API says what an answer to wrong input really looks like.
- The live version refused PDFs that had arrived completely, when somebody added them for the first time.
- PDFs in the live version can be read in browsers that are a year old. A lost connection, an ended session and a tab from before
  a release say how to go on. The number of a footnote no longer changes the number before it.
- Titles of articles that stand close to their text are recognised.
- The nightly backup works for a database of any size, and `docs/live.md` describes the way back. The first practice showed that
  a new database refused the rights of Neon's own roles, so these are left out now.
- The live version sorts the passages that it found. Before, Cloudflare did not know the model, and the search went on without it.
- People who are invited to the live version get an email that says how to sign in. The operator can send it again.
- Deleted people, files and unfinished uploads leave no PDFs in the storage of the live version.
- The note about wine says clearly that wine under 2.50 euro a bottle gets no lower duty.
- In tables of the agreement, a cell over several rows stands in each of them. Before, numbers of the duty tables for wine and
  cars stood in the wrong column. This also works for a table that goes on after a page break.
  Run `tradecore library build` and `niryat index-library` once after the update.
- In a table header with two levels, every column has its full name, so the car quotas stand under the right price.
- Databricks reads corrected notes and product names. Before, these files always had the same name, and Auto Loader reads
  each name once.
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
- The start script no longer rebuilds the rules engine at every start.
- An invoice number or a PAN that looks like a personal identifier only becomes an invoice number if we asked for one, or if
  the message says "invoice". Visitors without an account do not share one limit for signing in.
- Today's GSP duties: 427 tariff lines keep an older, lower rate (Article 7(3) of Regulation 978/2012), and rates up to 1 %
  are not charged. For 381 more lines the older rate is uncertain, so the app asks the user to check TARIC.
- Averages that end in 5 are now rounded the same way by every engine. Some duties of products changed by 0.01 points.
- Personal identifiers are removed before the assistant starts, so they cannot reach a trace.
- A country that sells nothing of a product to the EU is no longer named as its strongest rival (one product: 030496).
