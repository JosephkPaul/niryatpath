# 18. The live version runs on three free plans, and the PDF chat at the edge

Status: accepted, 24 December 2026

## Context

Ten business owners should use the app every day. They upload large PDFs with trade rules, ask questions, and need citations
that they can check. The owner of the project pays nothing and gives no provider a payment card. AWS ([13](0013-cloud-on-lambda.md))
and Databricks ([12](0012-databricks-as-a-bundle.md)) stay in the repository for later.

No free plan without a card keeps a container awake. The free servers of Render sleep after 15 quiet minutes, have a tenth of a
processor, and need more than a minute to start. That is too slow for the main job of the users.

## Decision

- **The PDF chat is a Cloudflare Worker** (`edge/`, TypeScript). It never sleeps. It has 10 ms of computing time for a request, so
  heavy work happens elsewhere: the browser reads the PDF and cuts it into passages, PostgreSQL searches, and the models run at
  Cloudflare. An answer goes through the Worker as a stream that it checks and passes on.
- **The browser reads the PDFs**, also scans (Tesseract). It sends each file directly to the storage. So the size of a PDF costs
  no server time, and the page beside the answer is the original one with the passage marked.
- **Neon** stores accounts, passages and PDFs. The Worker signs in with a role of its own, and row-level security shows this role
  only the rows of one person. A forgotten filter cannot show a file to somebody else.
- **Python and Java stay as they are**, on two free servers of Render. The Worker is the only way to them: they answer only
  requests with its key. A page wakes them when somebody opens the tools, and says how long it takes.
- **Sign-in is a code by email**, sent through a free Gmail address. There are no passwords, and only invited people get a code.
- **Models are open** ([16](0016-open-models.md)): Gemma 4 26B writes, EmbeddingGemma 2 and a BGE sorting model search.
- **Every number and citation is checked.** The answer may cite only passages that the model got. A statement with a number that its
  passages do not contain is removed, and the answer says so.
- **The app stops before the provider does.** Counters in the database keep a reserve below each free limit, give each person a
  share, and say what still works.

## Consequences

- There are two backends. The Worker owns accounts, files and questions about files. The Python API owns everything else. The
  shapes of the data that both sides of the PDF chat use are in one file (`web/src/files/contract.ts`).
- The structure of the database still has one owner: the migrations of the Python API.
- Limits are real: about 100 written answers a day for all together, 5 GB of PDFs, no promise of uptime.
- A person who needs more can move each part alone: the Worker and Neon have paid plans, and the tools run in any container.

## Measured on a laptop, 24 December 2026

| | |
| --- | ---: |
| Computing time of the Worker: list of files, 12 passages of a new file, a question (free: 10 ms) | 3, 5 and 8 ms |
| Search in 7,900 passages, as the role with row-level security | 0.13 s |
| Database: products, index and 6,773 passages of official texts | 90 MB |
| Python API with a tenth of a processor and 512 MB: start, memory | 81 s, 141 MB |
| Rules engine with the same | 68 s, 106 MB |

How often the right passage is among the eight that the writer reads (`edge/dev/evaluate.ts`, questions from `evals/library.yaml`):

| Questions | Found by the search (40) | Among the 8 |
| --- | ---: | ---: |
| 34 about official texts, used for improving the search | 94 % | 88 % |
| 15 about three real PDFs, used for improving the search | 93 % | 80 % |
| 16 about official texts, kept aside | 81 % | 56 % |

The last line is the honest one, and it is small. Smaller open models took the place of those at Cloudflare: `bge-m3` for
the embeddings and MiniLM for the sorting. So the numbers have to be measured again with the real ones after the first release.
