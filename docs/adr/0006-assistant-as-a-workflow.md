# 6. The assistant is a workflow; free agents stay at the edges

Status: accepted, 21 December 2026

## Context

An agent that chooses its own steps is flexible but hard to test, slower and more expensive. Questions about this agreement
need the same steps almost every time: find the product, call the calculators, read the notes, write, check.

## Decision

The main assistant is a LangGraph workflow:

```mermaid
flowchart LR
  guard[Guard: remove personal IDs, spot attacks] --> plan[Plan: topics, product, searches]
  plan --> product[Find the product]
  product --> tools[Tools, at the same time]
  product --> notes[Search the notes]
  tools --> write[Write with citations]
  notes --> write
  write --> verify{Every number and citation known?}
  verify -- no, once --> write
  verify -- no, again --> template[Answer from a template]
  verify -- yes --> answer[Answer]
```

- Numbers come from tools, explanations from curated notes. The check refuses an answer with a number that is in neither.
- A document that has legal effect is saved only after the user approves it (`interrupt()` in LangGraph).
- Real agents are used where their freedom helps and a mistake is cheap: a crew of four writes export plans (CrewAI), and
  other assistants can use our tools through MCP. Both use the same tool functions as the workflow.
- Without any language model the workflow still answers, from rules and templates. Tests use this path, and it is the
  fallback in production.

## Consequences

- Answers are fast and repeatable, and every step can be measured (`evals/`).
- The check finds invented numbers. It cannot find a wrong sentence without numbers, so small models still need care.
- A question that needs an unusual combination of steps gets a plainer answer than a free agent could give.
