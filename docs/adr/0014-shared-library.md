# 14. Models and trade documents are stored once

Status: accepted, 22 December 2026. Extends [4](0004-treaty-data-and-licences.md)

## Context

The assistant cited notes that we wrote ourselves, with a link to the official page. Users want to see the article. That needs
the official texts: the agreement, about 35 EU laws, Indian export rules and some guidance pages. Together with the AI models
this is more than 8 GB, and the three stages live in separate folders on one computer.

## Decision

- One folder named `shared` holds the models, the documents and their search index. A stage looks for it in its own folder and
  in the folders above, or takes `NIRYAT_SHARED_DIR` (Python packages: `TRADECORE_SHARED`). It never makes its own copy.
  Ollama already keeps its models once for the whole computer.
- The repository holds the list, not the files: `data/library/india-eu.yaml` names every document with its official address,
  SHA-256 sum, version and licence. `tradecore library fetch` downloads what is missing and refuses a changed file.
- `tradecore library build` cuts the documents into passages, one per article or group of paragraphs, each with its place
  (article, page). It reads only documents that have changed. `tradecore library status` shows what is missing.
- Nobody updates a law automatically. A person reads what is new and then changes its entry in the list.
- Another agreement is another list in `data/library`. The code does not know which agreement it reads.
- The app serves our copy of a document, opened at the cited page, and links to the official one.
- A website that refuses automated downloads is only linked.
- Containers get the folder as a volume that they can only read. Their images hold the list, but no document.
- The page "Documents" shows the whole list. Each entry opens our copy, the official page, or both.

## Consequences

- A fresh clone still works without the folder: the assistant then uses the notes only. CI runs this way.
- The number of passages grows with each agreement, but the vectors are kept by text, so only new passages cost time.
- A consolidated EU text has no legal effect. The app names it as such and links to the Official Journal through EUR-Lex.
- If someone deletes the folder, all stages lose their documents at once. One command brings them back.
