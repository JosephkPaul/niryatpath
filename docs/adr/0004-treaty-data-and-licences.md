# 4. How treaty data is stored

Status: accepted, 21 December 2026

## Context

The official text is nine PDFs with 3,761 pages. The tables are drawn as lines with loose text inside: a cell can wrap
over many lines, and reading them by text position merged rows by mistake.

## Decision

- The parser reads the ruling lines of the PDF and takes the text inside each cell.
- The PDFs are not in the repository. `tradecore fetch-official` downloads them and checks SHA-256 sums, so a changed file is
  noticed.
- The repository stores the extracted facts (codes, rates, categories, rules) with document and page, and our own notes in
  our own words. EU documents may be reused with attribution under Commission Decision 2011/833/EU.
- `pypdfium2` (permissive licence) is used instead of PyMuPDF (AGPL).

## Consequences

- A fresh clone works offline.
- Every fact can be traced to a page.
- If a corrigendum is published, the checksum test fails until somebody reviews it.
