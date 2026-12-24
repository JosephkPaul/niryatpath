# 17. The assistant searches the official texts through our notes

Status: accepted, 24 December 2026. Extends [14](0014-shared-library.md)

## Context

The assistant answered from 160 passages of our own notes. Now it can also use 6,773 passages of the agreement, EU laws and
guidance pages. Exporters ask in everyday words ("my container changes the ship in Dubai"), and laws use other ones ("transport
of products through a third country"). A search over all passages alone found the right place among the first three for about
half of our questions, and the model that sorts the results gave many right passages a very low score.

## Decision

- The notes stay the first source. They answer in plain words and name the articles they were written from.
- Candidates for a place in the law come from three sides: the article that the question names, the articles behind the best
  note, and a search by words and by meaning over everything. The model that sorts notes sorts these too, and an article behind
  a good note gets part of the relevance of that note.
- An answer shows at most two places, and only those with a relevance of 0 or more. A wrong place is worse than none.
- A law speaks for itself if a question names an article that no note explains. Then the answer quotes it.
- If the best note has a relevance below -7 and no law fits, the assistant says that it did not find anything.
- Duties and origin rules still come from the tables in `data/reference`. The long list of origin rules (Annex 3-B) is found only
  by its name.
- Words and vectors of all passages are in one file beside the documents, and the app reads it into memory. No database holds
  them. `niryat index-library` makes the file. The app never does, because it takes about ten minutes.
- That is true for the stack in Docker too. Its notes and products are searched in PostgreSQL ([8](0008-postgresql-as-the-only-store.md)),
  the official texts in the file, so that every stage gives the same places and nobody makes a second index.
- A note opens at the article that its text names, or else at the first one of its source, in our copy and on the official page.
- The index carries a checksum of all texts. If they do not match, the app uses the notes alone and logs a warning.

## Consequences

| Measured on a laptop, 24 December 2026 | |
| --- | ---: |
| Files: passages and index | 1.5 MB + 6.8 MB |
| More memory for the API | 65 MB |
| Longer start | 0.8 s |
| Search over all passages, without sorting | 0.015 s |
| A question without a language model, median (before: 0.6 s) | about 1.3 s |

- The time goes into sorting about ten more passages. The smaller model that the app uses by default should need about half of it.
- The files fit into the Lambda function with 1.77 GB, and they need no space in the free database. The release does not make them
  yet: the documents are not in the repository, so the workflow has to download them first or take the index from a bucket.
- Our copies of the documents are not part of the cloud version. There a citation opens the official page.
- The quality is in [evals/README.md](../../evals/README.md).
