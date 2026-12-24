"""Bronze: every file as it arrived. Auto Loader remembers which files are done."""

from __future__ import annotations

from niryat_lakehouse.settings import settings
from niryat_lakehouse.tables import FEEDS, Feed
from pyspark import pipelines as dp
from pyspark.sql import DataFrame
from pyspark.sql import functions as F

here = settings(spark)


def ingest(feed: Feed) -> None:
    """Defines one streaming table. A function, because a decorator inside a loop would only see the last feed."""

    @dp.table(
        name=here.table("bronze", feed.name), comment=feed.comment, table_properties={"quality": "bronze"}
    )
    def load() -> DataFrame:
        reader = (
            spark.readStream.format("cloudFiles")
            .option("cloudFiles.format", feed.format)
            .option("rescuedDataColumn", "_rescued_data")
        )
        if feed.may_grow:
            # A new field becomes a new column. The known ones are named, so a day without data changes nothing.
            reader = reader.option("cloudFiles.schemaEvolutionMode", "addNewColumns")
            reader = reader.option("cloudFiles.schemaHints", feed.schema)
        else:
            # An official file with another layout is suspicious. Its surprises land in _rescued_data.
            reader = reader.schema(feed.schema)
        if feed.format == "csv":
            reader = reader.option("header", True).option("multiLine", True).option("escape", '"')
        return reader.load(f"{here.landing}/{feed.name}").select(
            "*",
            F.col("_metadata.file_path").alias("source_file"),
            F.col("_metadata.file_modification_time").alias("file_time"),
            F.current_timestamp().alias("ingested_at"),
        )


for feed in FEEDS:
    ingest(feed)
