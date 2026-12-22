"""Business numbers for CloudWatch, written as log lines (embedded metric format). That needs no agent and no API call."""

from __future__ import annotations

import json
import sys
import time

NAMESPACE = "NiryatPath"


def emit(environment: str, **values: float) -> None:
    """One line with several metrics, for example ``emit("prod", ModelCostUsd=0.002)``."""
    line = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": NAMESPACE,
                    "Dimensions": [["Environment"]],
                    "Metrics": [{"Name": name} for name in values],
                }
            ],
        },
        "Environment": environment,
        **values,
    }
    print(json.dumps(line), file=sys.stdout, flush=True)
