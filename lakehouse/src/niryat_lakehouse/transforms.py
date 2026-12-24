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


def documents(raw: DataFrame) -> DataFrame:
    """Only the newest list counts, so a document that may no longer be used disappears with the next one."""
    from pyspark.sql import Window

    everything = Window.partitionBy(F.lit(1))
    newest_list = raw.withColumn("_newest", F.max("file_time").over(everything)).where("file_time = _newest")
    return newest_list.select(
        "id",
        "title",
        "short_title",
        "publisher",
        "version",
        "licence",
        "note",
        "link",
        "made_from",
        F.from_json("places", "ARRAY<STRING>").alias("places"),
        F.expr("try_cast(passages AS INT)").alias("passages"),
    )


def passages(raw: DataFrame) -> DataFrame:
    lists = {name: F.from_json(name, "ARRAY<STRING>") for name in ("topics", "hs")}
    return _typed(raw, {"page": "INT"}).withColumns(lists)


def library(passages: DataFrame, documents: DataFrame) -> DataFrame:
    """Every passage with its document. Text of an older version of a document has no partner here and drops out."""
    about = documents.select(
        F.col("id").alias("document_id"),
        "made_from",
        "short_title",
        "title",
        "publisher",
        "version",
        "licence",
    )
    joined = passages.join(about, ["document_id", "made_from"])
    # The same words as in the search of the app, so that both searches can be compared.
    embedding_text = F.concat_ws("\n", F.concat_ws(". ", "short_title", "heading"), "text")
    return joined.select(
        "id",
        "document_id",
        "short_title",
        "title",
        "place",
        "heading",
        "text",
        "topics",
        "hs",
        "page",
        "anchor",
        "link",
        "publisher",
        "version",
        "licence",
        embedding_text.alias("embedding_text"),
    )


def library_check(passages: DataFrame, documents: DataFrame) -> DataFrame:
    """One row per document: what should be there, and what is."""
    found = passages.groupBy("document_id", "made_from").agg(
        F.count("*").alias("found"),
        F.count_distinct("place", "text").alias("different"),
        # "Article 3.22, page 64" is a part of "Article 3.22".
        F.collect_set(F.regexp_replace("place", ", page \\d+$", "")).alias("found_places"),
    )
    wanted = documents.select(
        F.col("id").alias("document_id"), "made_from", "places", F.col("passages").alias("expected_passages")
    )
    count = F.coalesce("found", F.lit(0))
    return wanted.join(found, ["document_id", "made_from"], "left").select(
        "document_id",
        "expected_passages",
        count.alias("passages"),
        F.size("places").alias("places"),
        F.array_except("places", F.coalesce("found_places", F.expr("ARRAY()"))).alias("missing_places"),
        (count - F.coalesce("different", F.lit(0))).alias("repeated"),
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
