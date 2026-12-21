# 1. One repository, three stages

Status: accepted, 21 December 2026

## Context

The product has a data platform, a Python API with AI agents, a Java rules engine and a web app. One person builds and learns
from all of them. The same features must run on a laptop, in Docker with free tools, and in the cloud.

## Decision

Everything lives in one repository. Each stage is a pull request and a release: v0.1.0 (local), v0.2.0 (open-source stack),
v1.0.0 (cloud). Stages differ only in adapters and configuration, never in business logic. For example, the search index is
FAISS, pgvector or Databricks AI Search behind one interface.

## Consequences

- A change to a duty rule, its SQL, its API and its page is one reviewable pull request.
- CI must only run what a change touches, or it becomes slow.
- Adapters need contract tests, because a feature that works on SQLite can fail on Postgres.
