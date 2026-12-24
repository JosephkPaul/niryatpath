"""Structured logs and Prometheus metrics."""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog
from prometheus_client import Counter, Histogram

HTTP_SECONDS = Histogram(
    "niryat_http_request_seconds",
    "Time to answer an HTTP request",
    ["method", "route", "status"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
LLM_TOKENS = Counter("niryat_llm_tokens_total", "Tokens used", ["model", "direction"])
ANSWERS = Counter("niryat_answers_total", "Assistant answers", ["intent", "outcome"])
NODE_SECONDS = Histogram(
    "niryat_assistant_node_seconds",
    "Time spent in each assistant step",
    ["node"],
    buckets=(0.005, 0.02, 0.05, 0.1, 0.5, 1, 2.5, 5, 10, 30, 60),
)


def configure_logging(*, as_json: bool, level: int = logging.INFO) -> None:
    """One format for our events and for the messages of libraries, on stderr.

    stdout stays free, because the MCP server speaks its protocol there when a desktop app starts it.
    """
    renderer: Any = structlog.processors.JSONRenderer() if as_json else structlog.dev.ConsoleRenderer()
    common: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.format_exc_info,
    ]
    structlog.configure(
        processors=[*common, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(sys.stderr),
        cache_logger_on_first_use=False,
    )
    handler = logging.StreamHandler()
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, renderer],
            foreign_pre_chain=common,
        )
    )
    logging.basicConfig(level=level, handlers=[handler], force=True)
    # These log every request at INFO, which drowns our own events. /metrics has the numbers.
    for name in ("httpx", "mcp", "uvicorn.access"):
        logging.getLogger(name).setLevel(logging.WARNING)
