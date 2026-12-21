# 2. Facts come from code, words come from models

Status: accepted, 21 December 2026

## Context

A wrong duty rate or a wrong origin decision costs a small exporter real money, and a false origin statement can mean
penalties. Language models sometimes invent numbers and articles.

## Decision

- Duty rates come from the parsed schedules. Staging, GSP and savings are plain Python with exact decimal arithmetic.
- Origin decisions come from the Java rules engine. It answers QUALIFIES, DOES_NOT_QUALIFY or NEEDS_REVIEW, and lists the
  reason for every test. If it cannot express a rule, it says NEEDS_REVIEW.
- The model chooses tools and writes the explanation. A guardrail then checks that every number and every citation in the
  answer appears in the tool results or the retrieved passages. If not, the answer is replaced by the plain facts.

## Consequences

- The app gives useful results with no model at all, which makes Stage 1 work without keys.
- Tests can pin exact results.
- The model can be small and cheap, because it does not need to know the treaty.
