"""Silver: typed, clean rows. Every function takes a DataFrame and returns one, so tests need no pipeline.

``try_cast`` turns a value that does not fit into NULL. The quality rules then report the row, and one bad line never
stops the whole load.
"""

from __future__ import annotations

from collections.abc import Iterator

import pandas as pd
from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from tradecore.marts import staging_curve as curve_of

CURVE_SCHEMA = "staging STRING, agreement_year INT, remaining_num BIGINT, remaining_den BIGINT"


def _typed(rows: DataFrame, types: dict[str, str]) -> DataFrame:
    empty_is_null = {
        name: F.expr(f"try_cast(NULLIF({name}, '') AS {type_})") for name, type_ in types.items()
    }
    return rows.withColumns(empty_is_null)


def tariff_lines(raw: DataFrame) -> DataFrame:
    numbers = {
        "source_page": "INT",
        "variant": "INT",
        "mfn_pct": "DOUBLE",
        "is_simple": "INT",
        "free_from_year": "INT",
        "gsp_pct": "DOUBLE",
    }
    return _typed(raw, numbers)


def imports(raw: DataFrame) -> DataFrame:
    return _typed(raw, {"year": "INT", "value_eur": "DOUBLE", "quantity_100kg": "DOUBLE"})


def answers(raw: DataFrame) -> DataFrame:
    """Events about answers of the assistant. They never contain the text of a question."""
    typed = _typed(
        raw,
        {
            "event_time": "TIMESTAMP",
            "exported_at": "TIMESTAMP",
            "rating": "INT",
            "input_tokens": "BIGINT",
            "output_tokens": "BIGINT",
            "cost_usd": "DOUBLE",
        },
    )
    return typed.withColumns(
        {
            "topics": F.from_json("topics", "ARRAY<STRING>"),
            "product_code": F.expr("NULLIF(product_code, '')"),
            "event_date": F.to_date("event_time"),
        }
    )


def notes(raw: DataFrame) -> DataFrame:
    return raw.withColumns(
        {
            "topics": F.from_json("topics", "ARRAY<STRING>"),
            "hs": F.from_json("hs", "ARRAY<STRING>"),
            # The title gives the embedding model context that the answer alone does not carry.
            "embedding_text": F.concat_ws("\n", F.concat_ws(". ", "title", "heading"), "text"),
        }
    )


def product_names(raw: DataFrame) -> DataFrame:
    return newest(raw, ["hs6"], "file_time").select("hs6", "name", "name_hi", "keywords")


def exporters(raw: DataFrame) -> DataFrame:
    return _typed(raw, {"is_active": "BOOLEAN", "taken_on": "DATE"})


def staging_curve(tariffs: DataFrame) -> DataFrame:
    """Which share of the duty is left in each year. The treaty logic is plain Python and runs on the workers."""

    def calculate(batches: Iterator[pd.DataFrame]) -> Iterator[pd.DataFrame]:
        for batch in batches:
            rows = list(curve_of(batch["staging"].tolist()))
            yield pd.DataFrame(rows, columns=["staging", "agreement_year", "remaining_num", "remaining_den"])

    return tariffs.select("staging").distinct().mapInPandas(calculate, CURVE_SCHEMA)


def newest(rows: DataFrame, keys: list[str], order_by: str) -> DataFrame:
    """One row per key: the one that arrived last."""
    from pyspark.sql import Window

    window = Window.partitionBy(*keys).orderBy(F.col(order_by).desc())
    return rows.withColumn("_n", F.row_number().over(window)).where("_n = 1").drop("_n")
