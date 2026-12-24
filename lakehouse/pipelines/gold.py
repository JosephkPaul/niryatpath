"""Gold: the tables that people and applications read. The SQL files are the same ones that DuckDB runs."""

from __future__ import annotations

from niryat_lakehouse import transforms
from niryat_lakehouse.settings import settings
from niryat_lakehouse.tables import PRODUCT_NAMES, gold_statements
from pyspark import pipelines as dp
from pyspark.sql import DataFrame

here = settings(spark)
COMMENTS = {
    "duty_timeline": "Duty of each EU tariff line in each year of the agreement.",
    "product_duty": "Duty of each product (HS6): today, and in years 1, 5 and 8.",
    "trade_position": "Share, rank and growth of each supplier of the EU, per product and year.",
    "opportunity": "Products ranked by what the agreement changes for Indian exporters.",
    "chapter_summary": "Savings per chapter, and how few products make most of them.",
}


def build(table: str, sql: str) -> None:
    @dp.materialized_view(
        name=here.table("gold", table),
        comment=COMMENTS[table],
        table_properties={"quality": "gold"},
        cluster_by_auto=True,
    )
    def run() -> DataFrame:
        return spark.sql(sql)


for table, sql in gold_statements(here.schemas):
    build(table, sql)


@dp.materialized_view(
    name=here.table("gold", "library"),
    comment="The text of the agreement and of the EU laws, with place, link, version and licence of each passage.",
    table_properties={"quality": "gold", "delta.enableChangeDataFeed": "true"},
)
def library() -> DataFrame:
    return transforms.library(
        spark.read.table(here.table("silver", "passages")),
        spark.read.table(here.table("silver", "documents")),
    )


@dp.materialized_view(
    name=here.table("gold", "product_names"),
    comment=PRODUCT_NAMES.comment,
    table_properties={"quality": "gold"},
)
def product_names() -> DataFrame:
    return transforms.product_names(spark.read.table(here.table("bronze", PRODUCT_NAMES.name)))
