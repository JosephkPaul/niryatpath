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
- **The search asks twice**, with the words of the person and with words as a law would use them, which the writer finds first. The
  writer then reads the ten best passages, at most two of one article and four of one annex, which is many tables under one heading.
- **Three opinions sort what was found**: the search itself, the sorting model, and the writer, who sees the beginning of the first 20
  passages and names those that answer the question. Without one of them the other two are enough.
- **Every number and citation is checked.** The answer may cite only passages that the model got. A statement with a number that its
  passages do not contain, or contain with another unit, is removed, and the answer says so.
- **An answer says when the texts do not answer.** Only then a second call asks for the rules that come closest. Without any, the
  person sees the nearest passages.
- **PDFs are shown in parts.** The browser asks the storage only for the pages that somebody looks at, because the traffic is
  limited. The last PDF stays open.
- **The database cleans up every night**: old uploads that nobody finished, old counters, and PDFs in the storage without a file.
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

How often the right passage is among those that the writer reads. The first version read eight, the present one reads ten:

| Questions about official texts | First version | Now |
| --- | ---: | ---: |
| 64, used for improving the search | 54 (84 %) | 59 (92 %) |
| 46, kept aside and never used for improving it | 34 (74 %) | 38 (83 %) |

The last line is the honest one. On these questions the gain is four of 46, which can partly be luck. Smaller open models took the
place of those at Cloudflare: `bge-m3` for the embeddings and MiniLM for the sorting.

### With the real models, 25 December 2026

The same questions, the texts and the models of the live version. "Without sorting" is how it ran in its first two days:
Cloudflare lists `bge-reranker-base-v2`, but answers "No such model" to every call, and the app goes on without it. Now
`bge-reranker-base` sorts, and a release stops if one of the models does not answer.

| Right passage among the ten that the writer reads | Without sorting | With `bge-reranker-base` |
| --- | ---: | ---: |
| 64, used for improving the search | 54 (84 %) | 57 (89 %) |
| 46, kept aside | 36 (78 %) | 39 (85 %) |
| 46, kept aside: right passage in the first place | 18 (39 %) | 23 (50 %) |

### A second look by the writer, 29 December 2026

The search found the right passage for almost every question, and the sorting lost it again. So the writer now helps to sort. Measured
on a laptop with smaller open models (Gemma 4 E4B, `bge-m3`, MiniLM), and not yet with those of the live version:

| 46 questions kept aside | Two opinions | Three opinions |
| --- | ---: | ---: |
| Right passage in the first place | 19 (41 %) | 30 (65 %) |
| Among the first three | 31 (67 %) | 39 (85 %) |
| Among the ten that the writer reads | 39 (85 %) | 41 (89 %) |
| The answer cites a right passage | 31 (67 %) | 33 (72 %) |

- The order is clearly better. The gain in the answers is two of 46, which can be luck: five got better and three worse.
- It costs about 23 units more for a question, so that the free units are enough for about 120 questions a day instead of 180.
- Three other ideas looked good on the 64 practice questions and did not help on these 46, so they are not in the app: 14 passages for
  the writer instead of ten (30 right citations instead of 31), 60 sorted passages instead of 40, and hints about legal words.
- These 46 questions have now decided about four ideas. The next change of the search needs new ones.

The check of numbers, tried with 100 sentences written for this: of 59 wrong ones it removes 43 (first version: 7), and of 41 right
ones 2 (first version: 11).
