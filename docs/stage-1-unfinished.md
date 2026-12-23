# Unfinished parts of stage 1

Work on these parts stopped on 23 December 2026, because the goal became a small product from what is ready. Everything is saved on this
branch and nothing was deleted. **Commit `bada5e8` is the last finished state:** the conversation page, the assistant that shows
its work, and the export plan that the rules write in one second. The commits after it start with `wip`. Do not merge them as they are.

Checked on 23 December 2026 at that commit: all 9 checks of `check.cmd` pass in 3.4 minutes, with 37 browser tests among them. Take
`scripts/check.py` from the end of this branch, an earlier version stops when `mypy` is not on the path.

With all parts together the web app does not build (type errors in `product.tsx` and `profile.tsx`), 2 of 38 web tests fail
(`lib.test.tsx`), and 2 Python tests fail (`test_tokens_expire_and_cannot_be_forged`, `test_the_crew_returns_a_checked_plan`).

| Part | What is there | What is missing |
| --- | --- | --- |
| Voice, photos, PDFs (`services/api/src/niryat_api/media`) | Speech through the local model: 18 of 360 words wrong on 16 English recordings, about 2 s each. PDFs with text: 74 of 74 facts on six made invoices, but the rules were tuned on the same files. Photos in strips: 48 of 63 facts on five made pages. A separate process with a time limit for PDFs | Measuring with the final code, real phone photos, a final review |
| Document library (`packages/tradecore/src/tradecore/documents`, `data/library`) | 54 official documents with checksums. A first index with 6,170 passages from 44 of them, each with its article or page. Commands `tradecore library status, fetch, build` | Check of random passages against the source, licence texts and download addresses that are marked as not confirmed |
| Search in the laws (`services/api/src/niryat_api/search/citations.py`, `excerpt.py`, `evals/library.yaml`) | First modules and questions, not connected to the assistant | Vectors, one search over notes and laws, citations with links, measuring |
| Visitors keep their work (`guests.py`, `routers/accounts.py`, `jobs.py`) | Registering turns a guest into the account, signing in moves the work, old guests are deleted, limits per address | Tests, the sign-in page, a security review |
| Better answers (`assistant/summaries.py`, `toolbox.py`, `guard.py`, `tests/test_claims.py`) | No text calls one of five compared countries the biggest rival | Skip the model when the rules understood everything, short replies such as "yes" or "IT services", the question above the cards |
| Simpler pages (`web/src/pages`, `web/src/components/facts.tsx`) | Texts and first components | The pages themselves. This part breaks the build |

To go on with one part, start a branch at `bada5e8` and take only its commit. Notes, measurements, recordings and trial scripts are on the
development laptop in `var/redesign`, the models and documents in the `shared` folder next to the repository.
