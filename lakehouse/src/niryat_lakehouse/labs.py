"""What the practice labs need: short names for the tables of the pipeline, and a schema to play in."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import SparkSession

VIEWS = {
    "tariffs": "silver.tariff_lines_eu",
    "imports": "silver.eu_imports_hs6",
    "answers": "silver.answers",
    "exporters": "silver.exporters",
    "opportunity": "gold.opportunity",
    "chapters": "gold.chapter_summary",
    "names": "gold.product_names",
}


def practice(spark: SparkSession, lab: str) -> str:
    """Creates views on the pipeline's tables and an empty schema for this lab. Returns the name of the schema.

    It looks for the tables of your own deployment first (``dev_asha_silver``), then for the shared ones (``silver``).
    """
    schemas = {row[0] for row in spark.sql("SHOW SCHEMAS").collect()}
    user = str(spark.sql("SELECT current_user()").first()[0]).split("@")[0]  # type: ignore[index]
    own = f"dev_{re.sub(r'\W', '_', user)}_"
    prefix = next((prefix for prefix in (own, "") if f"{prefix}silver" in schemas), None)
    if prefix is None:
        raise RuntimeError(
            "There are no tables yet. Deploy the bundle and run niryat-refresh first, see labs/README.md."
        )
    for view, table in VIEWS.items():
        spark.table(f"{prefix}{table}").createOrReplaceTempView(view)
    mine = f"{prefix}lab_{lab}"
    spark.sql(f"DROP SCHEMA IF EXISTS {mine} CASCADE")
    spark.sql(f"CREATE SCHEMA {mine}")
    spark.sql(f"USE {mine}")
    print(f"Views: {', '.join(VIEWS)}. New tables of this lab go to the schema {mine}.")
    return mine
