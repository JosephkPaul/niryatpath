# 7. Which language models are used where

Status: accepted, 21 December 2026

## Context

The goal for the cloud version is the lowest cost that still serves 100 users. Models can be reached through four providers,
and prices differ by a factor of 40 between the smallest and the largest Claude model.

## Decision

| Where | Default | Why |
| --- | --- | --- |
| Local, no key | none (rules and templates) | Works at once, costs nothing, never invents |
| Local with Ollama | `qwen2.5:7b-instruct` | Open weights, runs on a laptop GPU with 8 GB |
| Anthropic API | `claude-opus-5-5` | Best answers; for judging in evaluations |
| AWS Bedrock | `global.anthropic.claude-haiku-5-5` | About 2.5 % of the price of Opus 5.5 per token |
| Databricks | `databricks-claude-haiku-5-5` | Same reason |

- The small model is safe here because it does not decide anything: numbers and verdicts come from code, and the check
  refuses answers with unknown numbers.
- `NIRYAT_LLM_MODEL`, `NIRYAT_LLM_PLANNER_MODEL` and `NIRYAT_LLM_JUDGE_MODEL` change the model for each job.
- A change of model needs a new evaluation (`niryat evaluate --gate evals/thresholds.yaml`) before it goes live.

## Consequences

- Cost per question is dominated by the notes that we send. They are limited to a few passages, and first answers are cached.
- If the evaluation shows weak answers with the small model, one setting switches to a stronger one.
