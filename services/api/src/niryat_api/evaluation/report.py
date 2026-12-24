"""Writes the results for people (Markdown), for machines (JSON) and for comparison over time (MLflow)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from niryat_api.evaluation.runner import Result
from niryat_api.llm.provider import model_name
from niryat_api.search.embedding import FASTEMBED_MODEL
from niryat_api.settings import Settings


def setup(settings: Settings) -> dict[str, str]:
    """What was tested. Two results can only be compared if you know the difference in the setup."""
    return {
        "llm": f"{settings.llm_provider}/{model_name(settings)}",
        "planner": model_name(settings, "plan"),
        "embedder": (settings.embedding_model or FASTEMBED_MODEL)
        if settings.embedder == "fastembed"
        else settings.embedder,
        "index": settings.index_backend,
        "reranker": settings.reranker_model if settings.rerank else "off",
    }


def write(
    folder: Path, name: str, settings: Settings, numbers: dict[str, float], results: Sequence[Result]
) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    made = f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC"
    rows = [
        {
            "id": result.question.id,
            "split": result.question.split,
            "passed": result.passed,
            "missing": result.missing,
            "forbidden": result.forbidden,
            "outcome": result.answer.outcome,
            "topics": result.answer.topics,
            "product": result.answer.product_code,
            "note_rank": result.note_rank,
            "checks": result.answer.checks,
            "seconds": round(result.seconds, 3),
            "cost_usd": result.cost_usd,
            "answer": result.answer.text,
            "verdict": result.verdict.model_dump() if result.verdict else None,
        }
        for result in results
    ]
    data = {"made": made, "setup": setup(settings), "numbers": numbers, "results": rows}
    (folder / f"{name}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )

    failed = [row for row in rows if not row["passed"]]
    lines = [
        f"# Evaluation: {name}",
        "",
        f"Made {made} with {', '.join(f'{k} {v}' for k, v in setup(settings).items())}.",
    ]
    lines += ["", "| Measure | Result |", "|---|---:|"]
    lines += [f"| {key.replace('_', ' ')} | {value:g} |" for key, value in numbers.items()]
    # Results of the test questions stay a number, so that nobody tunes the prompts for single test questions.
    shown = [row for row in failed if row["split"] == "dev"]
    lines += [
        "",
        f"## Failed questions ({len(failed)}, of which {len(failed) - len(shown)} are test questions)",
        "",
    ]
    lines += [
        f"- **{row['id']}** ({row['outcome']}): missing {row['missing']}, forbidden {row['forbidden']}"
        for row in shown
    ]
    path = folder / f"{name}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def log_to_mlflow(settings: Settings, name: str, numbers: dict[str, float], folder: Path) -> None:
    import mlflow

    mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
    mlflow.set_experiment(settings.mlflow_experiment)
    with mlflow.start_run(run_name=name):
        mlflow.log_params(setup(settings))
        mlflow.log_metrics(numbers)
        mlflow.log_artifact(str(folder / f"{name}.json"))
