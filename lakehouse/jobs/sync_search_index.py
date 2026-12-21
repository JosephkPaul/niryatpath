"""Creates the AI Search index for the notes, updates it, or removes it with its endpoint.

The index follows the table: it reads the change data feed, so only new and changed passages are embedded again.
"""

from __future__ import annotations

import argparse

from databricks.ai_search.client import AISearchClient

parser = argparse.ArgumentParser()
parser.add_argument("--source", required=True, help="catalog.schema.table with the column embedding_text")
parser.add_argument("--index", required=True, help="catalog.schema.index")
parser.add_argument("--endpoint", required=True)
parser.add_argument("--embedding-model", default="databricks-gte-large-en")
parser.add_argument(
    "--remove", choices=["true", "false"], default="false", help="delete the index and the endpoint"
)
arguments = parser.parse_args()

client = AISearchClient(disable_notice=True)
if arguments.remove == "true":
    if client.endpoint_exists(arguments.endpoint):
        if client.index_exists(arguments.endpoint, arguments.index):
            client.delete_index(arguments.endpoint, arguments.index)
        client.delete_endpoint(arguments.endpoint)
    raise SystemExit("The index and its endpoint are gone. They cost nothing any more.")

if not client.endpoint_exists(arguments.endpoint):
    client.create_endpoint_and_wait(arguments.endpoint, endpoint_type="STANDARD")

if client.index_exists(arguments.endpoint, arguments.index):
    client.get_index(arguments.endpoint, arguments.index).sync()
    print("The index reads the changes now.")
else:
    client.create_delta_sync_index_and_wait(
        endpoint_name=arguments.endpoint,
        index_name=arguments.index,
        source_table_name=arguments.source,
        primary_key="id",
        embedding_source_column="embedding_text",
        embedding_model_endpoint_name=arguments.embedding_model,
        pipeline_type="TRIGGERED",  # CONTINUOUS would run, and cost, all day
    )
    print("The index is ready.")
