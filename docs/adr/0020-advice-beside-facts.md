# 20. Advice stands beside the facts, and chats may be read after a notice

Status: proposed, 29 December 2026. Changes the PDF chat of [18](0018-live-on-free-plans.md) and builds on
[19](0019-guardrails-in-layers.md).

## Context

The first version of the chat was no help with some kinds of question. They ended in "The texts do not answer
this" or in a rule that did not fit. The reasons were in our own instructions and not in the model:

| Kind of question | What came back | Why |
| --- | --- | --- |
| A question about the last answer | "The texts do not answer this question" | Each message was searched as if it stood alone, and the answer before was only text without its sources |
| A greeting, or a wish that is too wide for one rule | the same | Every reply needed a cited passage. A greeting or a question back could not pass the check |
| A wish to sell goods to the Union | the rule for exports *from* the Union | Neither the search nor the writer knew that the person sells from India |
| A clear question about a duty | a right answer in the words of the law, without a next step | "Use only the passages. Never add anything" |

## Decision

- **An answer has two parts, with a line `---` between them.** Above it are facts, and the rules for them stay as strict as
  before: every statement names its passage, and every number is checked. Below it is advice: next steps, one question back, and
  up to three replies to tap.
- **Advice needs no source, so it may say less.** The same check takes a sentence out of it if it states a duty or a right, has a
  number that neither a text nor the person named, or has an address or an account that the person did not write. The page shows
  advice in a box that says "my advice, not a rule".
- **Advice falls with its facts.** If the facts did not pass the check, the advice is not shown either.
- **A new outcome, `talk`,** is a reply without facts: to a greeting, to a thank-you, or to a wish that is too wide for one rule.
  Greetings are found by their words. They need no search and have instructions of their own, because with ten passages in front
  of it a small model answers "hi" with ten rules.
- **Facts and advice are two calls of the model.** The first one reads the passages and writes only facts. The second one reads the
  question and the finished facts, but no passage, and writes the advice. At first one call did both, see "One call or two" below.
  It also means that a file cannot whisper anything to the advice, and that an answer keeps its facts when the advice fails.
- **When the texts are silent, one more call names the closest rule** before the advice. It also says when a wish is too wide for any
  rule, such as "what can I sell abroad?". Then nobody has to read that the texts are silent.
- **The check finds a forgotten source.** If a statement repeats a number, the passage with this number and most of its words becomes
  its source. Before, it got the mark "(no source)".
- **A refused answer still has a way on.** If no sentence passes the check, nothing of the answer is kept, not even its advice. A
  call that sees no passages asks the person one question back.
- **No reply to tap leads to a wrong invoice.** The model once offered "Is there any way to lower the value for customs?". Such replies
  are taken out by their words, and the instructions say so too.
- **A short message keeps the sources of the last answer.** They take the last three of the ten places. The question that the
  assistant asked also goes to the search, so that "leather handbags" is understood.
- **Our guides stand beside the laws.** `data/knowledge` answers what no law does: how to begin, how to find a buyer, what a term
  means. Their name says that they are ours and when we checked them, and a law counts more.
- **Chats may be read after a notice, until somebody switches it off.** Joseph decided on 29 December 2026 not to ask. The notice
  stands on the start page once, with the switch, and a line below the question box stays. The database marks each answer when it
  is saved: after the notice, while reading is on, and only if no PDF of the person had a part in the conversation. Whoever
  improves the app reads the view `readable_chats`, which has no names. Switching it off takes all marks back.

## One call or two

One call for both was the first version. On our own 35 questions it looked fine. On the 46 questions about the official texts that were kept
aside, it wrote "not in the files" much too often: a small model that may give advice instead gives up on the facts too early. Same ten
passages for each version, writer `gemma4:e4b-it-qat`, 29 December 2026:

| 46 questions | Rules of the live version | Facts and advice in one call | In two calls |
| --- | ---: | ---: | ---: |
| Right, and cites the right passage | 33 | 23 (again 23 with another seed) | 32 |
| "Not in the files" | 5 | 19 (18) | 7, and in 3 of them the passage was really missing |
| Tokens read and written | 2,823 and 152 | 3,927 and 195 | 4,063 and 226 |
| Seconds, half of the answers | 5.5 | 6.8 | 8.9 |

Larger open models (120B and 12B) hardly showed the drop. These 46 questions chose between one call and two, so they are no longer
untouched, and the next change needs new ones. "Measure the live search" with `answers` asks them with the writer of the live version. There, two calls gave 37 right with the right passage, and "not in the files"
2 times (30 December 2026). The other two versions were not asked there.

## Consequences

- One answer costs more units, for the advice and for one more turn of memory. Together with the second look of the search
  ([ADR 18](0018-live-on-free-plans.md)), the free units are enough for about 100 questions a day from all people together. This is
  an estimate from the tokens of the table above. The page "Free services" shows what is really used.
- An answer takes longer: on a laptop about 19 seconds with the whole search instead of 10. The facts come first. With the live
  models they were complete after 6.9 seconds for half of the questions, and after 20 seconds for 95 %.
- **Words have to come while they are written.** Eight questions in the live app on 30 December 2026, one after the other: the facts were
  complete after 9.5 seconds for half of them, and the whole answer after 14 (before the advice: 6). Two hung in one call of the writer, for 46
  and 49 seconds. And the person saw a part only when all of it was written, because `pipeTo` in Cloudflare's runtime collects
  thousands of letters first. Now the Worker reads the stream itself and shows about 50 words at a time. And it asks the model
  again when no word has come after 5 seconds. Of 100 calls on the same day, half began within 0.4 seconds, 9 after more than 5, and 3 after more
  than 40; no call hung in the middle. An answer needs four or five calls, so every third one had to wait. This costs some computing time, about 3 ms more on the scale of `edge/dev/measure.ts` (15 before).
- **Weak answers from the live app**, asked again with the live writer ([evals](../../evals/README.md#weak-answers-from-the-live-app)). A deadline that was
  over sounded like one to come: now the passage itself says "(this day is over)". A rule about construction goods made the advice ask which building
  materials the person sells: one more sentence stands at the end of the instruction, where a model follows best. The limit for fresh turmeric was told for
  turmeric powder, and ginger powder got the one for seed spices: two rules say what a form and a group of spices are. They come only with a passage
  about fresh goods or spices, because on a laptop the longer instruction made two other answers worse. The search and the end of the instruction name
  the group of a spice too, because the tables of the law never say "turmeric".
- **Follow-up answers without a source**: the writer sees its earlier answers without their citations and copied that. Now the end of the instruction
  says that they are missing there and that the new answer needs them.
- The advice makes the chat more helpful, not more accurate: see the results in [evals](../../evals/README.md).
- Nothing proves advice. A wrong tip without a number and without a "must" passes the check. The label, the instruction and
  `evals/talks.ts` are the protection.
- The line and the replies are part of the saved text. So the database needs no new column for them, and old answers still work.
- Chats from before the notice stay closed, also for improvements.
- India's Digital Personal Data Protection Act (section 6) asks for a "clear affirmative action", and silence is none. Most of its
  duties are expected from May 2027, 18 months after its rules. Before that day the default has to be looked at again.
