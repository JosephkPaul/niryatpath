# How NiryatPath is tested

Tests answer one question: **may this version go online?** This page says which kinds there are, why, and how to run them.

## All at once

```powershell
.\.venv\Scripts\python scripts/check.py
```

It runs what CI runs, on a laptop and without an account or a key. Single parts: `python scripts/check.py python` or `web`.

## The kinds, from fast to slow

| Kind | Question that it answers | Where | How many, 25 December 2026 |
| --- | --- | --- | ---: |
| Types and style | Does everything fit together? | mypy, tsc, ruff, biome | every file |
| Unit | Does one function do its job? | `services/api/tests`, `packages/*/tests`, `edge/tests`, `web/tests`, JUnit | Python 882, TypeScript 379, Java 51, with the four kinds below |
| Property | Does a rule hold for hundreds of invented inputs? | `edge/tests/properties.test.ts`, Hypothesis in `packages` | 7 rules in TypeScript, each with 60 to 2,000 inputs |
| Integration | Do the program and a real database fit together? | `edge/tests/files.test.ts` with PostgreSQL in memory (PGlite), `test_postgres.py` | 27 and 7 |
| Contract | Do two programs understand each other? | `test_engine_contract.py` (Python and Java), `web/openapi.json` (Python and TypeScript) | every address and field |
| Security | Can somebody without rights read, change or break something? | `edge/tests/security.test.ts` | 74 |
| Replay | Does a new guardrail harm the answers of a real model? | `edge/tests/replay.test.ts` | 35 answers |
| Journeys | Can a person do the main tasks in a real browser? | `web/e2e`, `web/e2e-live` (Playwright, with an accessibility check) | 30 |
| Random requests | Does the API crash with inputs that nobody thought of? | `scripts/random_requests.py` (Schemathesis) | about 2,700 requests |
| Security scan | Are there known mistakes in the code, the workflows or the libraries? | `scripts/scan.py` (Semgrep, zizmor, npm audit, pip-audit), gitleaks and Trivy in CI | no open finding |

These need more time or a graphics card, so a person starts them, before a release that changes the assistant:

| Kind | Question that it answers | How |
| --- | --- | --- |
| Evaluation of answers | How many answers are right, and do they name the right page? | [evals](../evals/README.md) |
| Attacks on the model | How many hidden orders does the assistant obey? | [evals](../evals/README.md) |
| Mutation | Would the tests notice a mistake? They notice 91 of 100 in the guardrails | `npm run test:mutations` in `edge/`. It changes the files for some minutes and puts them back, so commit first |
| Load | What happens when ten people work at once? Without the models, half of the questions take about 0.5 s, 95 % under 0.9 s | `node dev/load.ts --people 10 --seconds 20` in `edge/` |

After a release, the workflow opens the live pages. If they do not work, it goes back to the version before (see [live.md](live.md)).

## Rules

- **A mistake gets a test before it gets a fix.** The test fails first, so it proves that it finds the mistake.
- **Attacks and load only ever go to a copy on this computer.** `scripts/random_requests.py` and `edge/dev/load.ts` cannot do anything else.
- **Tests use the real thing where that is cheap**: the real SQL in a real PostgreSQL, and the real Java engine. Only the models are
  replaced, because their answers change.
- **A number of coverage is no goal.** Mutation tests say more: a program changes `<` to `<=` and looks whether a test fails.
- **An exception has a reason in the code.** See `ACCEPTED_ADVISORIES` in `scripts/scan.py`.

## What the tests of 25 December 2026 found

| Mistake | Found by |
| --- | --- |
| A person whose files are quoted twice in one answer could not be deleted (error 500) | security test |
| The live app read a request of any size into its memory, even from people who had not signed in | security test |
| In answers with a numbered list, "1." could lose its sentence | mutation test |
| A right sentence was removed because the model wrote its number as a formula | evaluation |
| One product with a price below 0.0001 made the whole list of products unreadable | random requests |
| The API described its answer to wrong input as something else than it is | random requests |
| Workflows kept a key of GitHub longer than they needed it | security scan |
| The assistant obeyed orders that were hidden in a PDF | attacks |

## What is not covered

- Nobody outside this project has tested the security. The threats we know are in the [threat model](threat-model.md).
- The evaluation of the PDF chat has 35 questions about invented documents. It notices a big change, not a small one: with 33 English
  answers, 91 % means "between 76 % and 97 %".
- The attacks ran against a smaller model than the live one.
- Hindi and Tamil answers of the PDF chat are measured with one question each. English comes first.
