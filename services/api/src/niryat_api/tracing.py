"""Records every step of the assistant in MLflow: prompts, tool calls, times and tokens."""

from __future__ import annotations

import structlog

from niryat_api.settings import Settings

log = structlog.get_logger()


def enable_tracing(settings: Settings) -> None:
    """Does nothing without a tracking server. A server that is down must never stop the assistant."""
    if not settings.mlflow_tracking_uri:
        return
    try:
        import mlflow

        mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
        mlflow.set_experiment(settings.mlflow_experiment)
        mlflow.langchain.autolog()
    except Exception as error:
        log.warning("tracing_is_off", error=str(error)[:300])
    else:
        log.info("tracing_is_on", experiment=settings.mlflow_experiment)
