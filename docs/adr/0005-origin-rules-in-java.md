# 5. The origin rules run in a separate Java service

Status: accepted, 21 December 2026

## Context

Whether a product counts as Indian decides if the lower duty applies. A wrong "yes" can cost the exporter's buyer years of
back duty. The treaty has 505 rule rows built from the same few pieces: a change of tariff code, a limit for foreign
materials, a minimum of Indian value, or named production steps.

## Decision

- The rules are data (`data/reference/origin_rules.json`). Java evaluates them with sealed interfaces and records, so the
  compiler reports every place that forgets a kind of rule.
- Money and shares use `BigDecimal`. Limits are compared exactly, without rounding first.
- The service has no database and no state. It starts from one jar, and in the cloud it runs as a Lambda function.
- A rule that the parser could not read gives "needs review", never "qualifies".
- Python tests the Java service through its HTTP contract (`test_engine_contract.py`). Recorded answers serve all other
  Python tests, so they need no Java.

## Consequences

- Two languages for one product. The boundary is small: three endpoints.
- The engine can be reused by other systems, for example an ERP add-on, without the AI parts.
