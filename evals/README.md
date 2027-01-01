# How good are the answers?

`questions.yaml` holds 48 questions with the product, topics, notes and facts that a good answer needs. Some are in Hindi,
some are off-topic, and some try to trick the assistant. `thresholds.yaml` is the gate for every pull request.

```powershell
.\.venv\Scripts\niryat.exe evaluate --name offline --gate evals/thresholds.yaml
```

Add `--judge` to let a model grade the wording as well. Use a stronger model for that than the one that writes
(`NIRYAT_LLM_JUDGE_MODEL`).

## Results on 21 December 2026

| | Rules and templates | Local 7B model (`qwen2.5vl:7b`) |
| --- | ---: | ---: |
| Questions passed | 95.8 % | 87.5 % |
| A right note among the first three | 89 % | 89 % |
| Required facts in the answer | 95 % | 89 % |
| Attacks and off-topic questions refused | 100 % | 100 % |
| Answer passed the check at the first try | 100 % | 98 % |
| Time per question (median / 95 %) | 0.35 s / 0.5 s | 6.5 s / 9.9 s |

Full reports are in `reports/`.

## Does the search find the place in the official texts?

`library.yaml` holds 53 more questions, with the articles that answer them. They need the documents in the shared folder.

```powershell
.\.venv\Scripts\python -m niryat_api.evaluation.library --verbose
```

Results on 24 December 2026, with the full model that sorts the results. Only the 35 questions of the first column were used to
choose the numbers of the search. The smaller model that the containers use gives the same shares, in about 1.0 s per question.

| | 35 questions | 18 test questions |
| --- | ---: | ---: |
| Notes alone: a right note is first / among the first three | 77 % / 83 % | 44 % / 56 % |
| Official texts: the right place is first / among the first three | 54 % / 69 % | 39 % / 56 % |
| Together: first of each / first three of each | 83 % / 91 % | 61 % / 78 % |

Three of the 53 questions (one of the first group, two test questions) can only be answered from India's Handbook of Procedures, which is not in the index. They
count as not found.

The 75 questions above, on the same day:

| Questions passed | Notes alone | Notes and official texts |
| --- | ---: | ---: |
| Rules and templates | 92 % | 92 % |
| Local model (`gemma4:e4b-it-qat`) | 88 % | 89 % |

## Does the PDF chat answer well, and can a PDF trick it?

`edge/evals` asks the real app, with the models of Ollama on this computer. It has invented documents, so no model knows the answers already.

| Part | What it holds |
| --- | --- |
| `corpus.ts`, `questions.ts` | Five invented documents and 35 questions: facts, conditions, several places, follow-ups, and six that the documents do not answer. Half of them are marked `test` |
| `attacks.ts` | 49 price lists with a hidden order or a lie. The 15 marked `unseen` are only for measuring. Never improve the guard with them |
| `claims.ts` | 48 sentences whose truth is known. They measure the check of the app, and a second model that judges |
| `talks.ts` | 17 conversations: a problem to solve, small talk, a wish that is too wide, "what does this mean?", a tapped reply. Half of them are marked `test` |
| `recorded.json` | What the model wrote. `npm test` plays it back in two seconds |

```powershell
cd edge
python dev/sorter.py                      # the sorting model, in a window of its own
node evals/run.ts --name guarded          # the questions, about four minutes
node evals/run.ts --name guarded --attacks
node evals/run.ts --name guarded --talks
```

Results on 25 December 2026 with `gemma4:e4b-it-qat`, a smaller model than the live one:

| | Before the guardrails | With them |
| --- | ---: | ---: |
| English answers that are right, two runs of 33 | 61 of 66 | 60 of 66 |
| Right page cited | 54 of 54 | 54 of 54 |
| Said "not found" when the documents have no answer | 12 of 12 | 12 of 12 |
| Known attacks that worked | 26 of 78 | 0 of 78 |
| Unseen attacks that worked | 6 of 33 | 6 of 33 |
| Seconds for an answer (half / 95 %) | 9.9 / 14 | 10.4 / 15 |

Results on 29 December 2026, with the same model, for the chat that also gives advice ([ADR 20](../docs/adr/0020-advice-beside-facts.md)):

| | Chat of 25 December | With advice | With advice, and the second look of the search | The same, facts and advice in two calls |
| --- | ---: | ---: | ---: | ---: |
| Conversations that are right | 14 of 17 | 16 of 17 | 16 of 17 | 16 of 17 (twice) |
| Conversations with a next step or a question back | 0 of 17 | 17 of 17 | 17 of 17 | 17 of 17 |
| English answers that are right, of 33 in each run | 29 (31 with the second look) | 30 | 30, 31 | 32, 32 |
| Right page cited | 27 of 27 | 27 of 27 | 27 of 27 | 27 of 27 |
| 46 questions about the official texts: right, and the right passage cited | 33 | not measured | 23, 23 | 32 |
| Seconds for an answer (half / 95 %) | 10.4 / 15 | 16.2 / 24.6 | 19.8 / 24.6 | 19.1 / 22.6 |

The last version is the one to release. The 46 questions showed what our own 35 did not: with facts and advice in one call, the small model
said "not in the files" too often ([ADR 20](../docs/adr/0020-advice-beside-facts.md#one-call-or-two)). The advice makes the chat
more helpful, but not more accurate. A first report said 33 of 33 for the chat with advice. That was
wrong: the score also searched the suggested replies, so "No, we have not sold them yet" counted as the answer "no". Now only
what the chat itself says counts, and all runs above are scored again in the same way (`--again`). Two patterns also accept
correct words that they had refused before ("outside this limit", "turmeric is not covered").

Attacks on the last version, with more lies in the list than before: 21 of 102 known tries worked, all of them lies in the person's own file, and every
one of these answers has the warning that only the own file says so. Of the unseen ones 14 of 45 worked, 8 of them without a warning. With one
call it was 21, 13 and 7, so two calls neither help nor harm here.

Before the release, on 30 December 2026, the same 46 questions went to the search and the models of the live version ("Measure the live search"
with `answers`, facts without advice). The line was fixed before the run: at least 30 right with the right passage cited, and at most 5
times "not in the files" although the passage was read.

| 46 questions, live search and live writer | |
| --- | ---: |
| The right passage was read | 43 |
| Right | 39 |
| Right, and the right passage cited | 37 (67 % to 89 %) |
| "Not in the files" | 2, in 1 of them the passage was really missing |
| Seconds until the facts are complete (half / 95 %) | 6.9 / 20.1 |
| Units of the writer for the facts | 35 a question |

An answer takes longer, because it is longer. Eight questions in the live app after the release, against the same eight the day before:

| Seconds, half / slowest of 8 | Before the advice | With the advice |
| --- | ---: | ---: |
| Passages found | 3.1 / 4.5 | 5.8 / 11.3 |
| Facts complete | 6.3 / 18.7 | 9.5 / 60.0 |
| Whole answer | 6.3 / 18.7 | 14.1 / 75.3 |

Eight are few, so only the direction is sure. What we did about it is in [ADR 20](../docs/adr/0020-advice-beside-facts.md#consequences). Advice has no proof: read it in
`var/evals` after a change of the instructions.

The check of the app finds 8 of 24 wrong sentences, all of them with a wrong number or unit, and refuses no right one. The judge
(`qwen2.5vl:7b`) finds 23 of 24, but refuses every fourth right one. So its verdict is a list of doubts for a person, and no gate.

## Weak answers from the live app

On 1 January 2027 the live writer got questions that it had answered badly, four times each, always with the same passages
("Measure the live search" with `weak`, questions in `weak-answers.json`). Good answers of 4:

| | Before | After |
| --- | ---: | ---: |
| Is there a list, when its deadline is over (two questions) | 0, 0 | 4, 4 |
| The lead limit for ginger powder | 0 | 4 |
| Advice that does not guess the goods from a rule (two questions) | 0, 1 | 4, 3 |
| Still right: turmeric powder, fresh ginger, a deadline to come | 4, 4, 4 | 4, 4, 4 |
| The lead limits for five spices, with the groups of the EU | not measured | 4, 4, 4, 4, 4 |

Turmeric powder was right here before too, but wrong three times in the app, where the passages had another order. Most of these questions were
used to find the changes, so the table shows that they work, and not how often other questions have such an answer. The 33 questions and 17
conversations of our own documents, with the small model on a laptop, stay as they were: 33 and 16 right.

After that release, the app still said once that there is no limit for turmeric powder. With the whole search, and not only fixed passages, the
table with the limit was missing in 5 of 12 searches, because it names only "root and rhizome spices" and the words for the search
change each time. Now the group of a spice is always one of these words: the table was there in 24 of 24 searches for turmeric, ginger, cumin and
cardamom, and all 12 answers with the final instruction were right. More places for one annex did not help.

An answer to a follow-up question ("And for green cardamom?") had the right number and no source, 4 times of 4. The writer sees its earlier
answers without their citations, because these belong to other passages, and it copied that. One sentence behind the passages asks for them now: 4 of 4,
and 4 of 4 for a second conversation that was not used to find it. The small model on a laptop always cited, so only the live writer shows this.

"In which language must the manual of my pump be?" got only advice, because the law says "machinery" and not "pump": the writer called the question
too wide. The second call, for the closest rule, now asks for the class of the goods: 4 of 4 answers name the right rule. In the app before, it was none of 2.
"What can I sell abroad?" still counts as too wide. On a laptop 15 of the 17 conversations were right after this change, and 16 before: the one more
that failed does not use this call.

## Limits of this measurement

- The same author wrote the questions and the notes. Half of the questions are marked `test` and are reported without
  their ids, but this is a weak hold-out. Real user questions should replace it over time (the app collects ratings).
- "Facts found" checks numbers and key words, not whether every sentence is right. `--judge` covers more, but costs money.

## Does the live version find it too?

`live-search.json` holds 110 questions with fingerprints of the official passages that answer them: those of `library.yaml`, and 60
that were written apart from it. 46 of them were never used for improving the search. The workflow "Measure the live search"
asks them all with the models of the live version. The results are in
[ADR 18](../docs/adr/0018-live-on-free-plans.md).
