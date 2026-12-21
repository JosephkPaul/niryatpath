# 10. A program watches the official sources, a person decides

Status: accepted, 21 December 2026

## Context

The agreement is signed but not in force. The start date, quotas and EU rules will change, and wrong news costs exporters money.

## Decision

Once a day the worker asks three official sources: EUR-Lex (SPARQL), the trade news of the European Commission and the
Press Information Bureau of India. It keeps titles that match our topics and stores them as "new". A member of staff reads the
original and publishes it, with one or two plain sentences, or ignores it. Only published news appear in the app.

No language model writes or publishes news, and notes never change by themselves. A note that nobody has checked for 90 days, or
whose text has changed, appears in the list "notes to check".

## Consequences

- News appear a day late, but nobody sees a wrong start date.
- TARIC and the German feed block programs, so they are not in the list. We do not work around that.
