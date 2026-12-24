"""Creates the AI Search indexes, updates them, or removes them with their endpoint.

An index follows its table: it reads the change data feed, so only new and changed passages are embedded again.
"""

from __future__ import annotations

import argparse

from databricks.ai_search.client import AISearchClient

parser = argparse.ArgumentParser()
parser.add_argument(
    "--index",
    required=True,
    action="append",
    nargs=2,
    metavar=("TABLE", "INDEX"),
    help="catalog.schema.table with the columns id and embedding_text, and catalog.schema.index. Can be repeated",
)
parser.add_argument("--endpoint", required=True)
parser.add_argument("--embedding-model", default="databricks-gte-large-en")
parser.add_argument(
    "--remove", choices=["true", "false"], default="false", help="delete the indexes and the endpoint"
)
arguments = parser.parse_args()
client = AISearchClient(disable_notice=True)


def remove() -> None:
    if client.endpoint_exists(arguments.endpoint):
        for _, index in arguments.index:
            if client.index_exists(arguments.endpoint, index):
                client.delete_index(arguments.endpoint, index)
        client.delete_endpoint(arguments.endpoint)
    print("The indexes and their endpoint are gone. They cost nothing any more.")


def update(table: str, index: str) -> None:
    if client.index_exists(arguments.endpoint, index):
        client.get_index(arguments.endpoint, index).sync()
        print(f"{index} reads the changes now.")
        return
    client.create_delta_sync_index_and_wait(
        endpoint_name=arguments.endpoint,
        index_name=index,
        source_table_name=table,
        primary_key="id",
        embedding_source_column="embedding_text",
        embedding_model_endpoint_name=arguments.embedding_model,
        pipeline_type="TRIGGERED",  # CONTINUOUS would run, and cost, all day
    )
    print(f"{index} is ready.")


if arguments.remove == "true":
    remove()
else:
    if not client.endpoint_exists(arguments.endpoint):
        client.create_endpoint_and_wait(arguments.endpoint, endpoint_type="STANDARD")
    for table, index in arguments.index:
        update(table, index)
