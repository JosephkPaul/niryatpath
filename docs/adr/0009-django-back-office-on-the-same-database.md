# 9. A Django back office on the database of the API

Status: accepted, 21 December 2026

## Context

Staff must check bad answers, keep the notes up to date, publish news and see the cost. Building those screens in React would
take weeks, and exporters would never see them.

## Decision

The back office is Django, because its admin gives lists, filters, permissions and an audit log for free. It reads the tables of
the API through models with `managed = False`. Its own tables (reviews, checks, users) live in the schema `backoffice`.

- The API owns the shared tables: only Alembic changes them. A test compares every Django model with the real tables.
- Staff log in to Django with their own accounts. They are not users of the app.
- A review of an answer can be exported as a new evaluation question, so a mistake found once is tested for ever.

## Consequences

- No API between the two, so a change of a shared table needs one pull request that touches both. In a monorepo that is easy.
- Rows of exporters are read-only for staff, apart from locking an account and restarting a job.
