# 15. The assistant keeps a case and asks one question at a time

Status: accepted, 22 December 2026. Extends [6](0006-assistant-as-a-workflow.md)

## Context

The first version had a good assistant next to seven pages with forms. To check the origin of a T-shirt, a user had to choose
a rule, tick steps from a list of 57 and type the value of every material. Small exporters know their business, not the words
of a customs form, and many would rather speak than type.

## Decision

- The conversation is the start page and needs no account. Forms are details behind it, filled in with what is known.
- Words, taps, speech and documents all become the same thing: facts of a *case* (product, buyer's country, value, materials,
  steps in India). The case belongs to the conversation, and every answer shows it, so that a wrong fact can be corrected.
- Code decides the next step, not the language model. It runs every tool that the facts allow at once.
- A question is only asked if its answer can change the result. For origin, code asks the rules engine twice for an unknown
  fact, with the best and with the worst value. If both verdicts agree, the fact does not matter.
- One question at a time, with up to four answers to tap. "I am not sure" is always possible, and leads to an honest "needs
  review", never to "qualifies".
- What the app assumed (Germany, a usual shipment) is marked as assumed. A legal document never uses an assumed fact and is
  saved only after approval.

## Consequences

- A tap needs no language model, so the usual path is fast and works without one.
- The rules engine answers more requests per question. They are cheap, about 5 ms each.
- The rule for "can this change the result" must be right for every kind of origin rule. Tests check it against the engine.
- Visitors without an account create rows in the database. They have a smaller daily limit and are deleted after 30 days.
