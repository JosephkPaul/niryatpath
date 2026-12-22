"""Amazon SQS wakes the function that runs background jobs, so no worker has to wait for them all day."""

from __future__ import annotations

import json
import uuid
from functools import cache
from typing import Any

#: SQS cannot hold a message back for longer.
MAX_DELAY_S = 900


@cache
def _client() -> Any:
    import boto3

    return boto3.client("sqs")


def send(queue_url: str, job_id: uuid.UUID, delay_s: int = 0) -> None:
    """The message only names the job. What it is about stays in the database."""
    _client().send_message(
        QueueUrl=queue_url,
        MessageBody=json.dumps({"job_id": str(job_id)}),
        DelaySeconds=min(max(delay_s, 0), MAX_DELAY_S),
    )
