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
- **When the texts are silent, a second call names only the closest rule.** The advice comes from the first call. When one call had
  to do both, the small model wrote advice and left out the rule that decides the case, such as "within 14 days".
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

## Consequences

- One answer costs more units, for the advice and for one more turn of memory. Together with the second look of the search
  ([ADR 18](0018-live-on-free-plans.md)), the free units are enough for about 95 questions a day from all people together. This is
  an estimate with 5,500 tokens read and 250 written. The page "Free services" shows what is really used.
- An answer takes longer: on a laptop 18 to 20 seconds instead of 10. The live models are not measured yet.
- The advice makes the chat more helpful, not more accurate: see the results in [evals](../../evals/README.md).
- Nothing proves advice. A wrong tip without a number and without a "must" passes the check. The label, the instruction and
  `evals/talks.ts` are the protection.
- The line and the replies are part of the saved text. So the database needs no new column for them, and old answers still work.
- Chats from before the notice stay closed, also for improvements.
- India's Digital Personal Data Protection Act (section 6) asks for a "clear affirmative action", and silence is none. Most of its
  duties are expected from May 2027, 18 months after its rules. Before that day the default has to be looked at again.
