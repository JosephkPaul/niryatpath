"""Where a run on Databricks reads and writes. The bundle passes the names, so no code depends on dev or prod."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyspark.sql import SparkSession


@dataclass(frozen=True, slots=True)
class Settings:
    landing: str
    schemas: Mapping[str, str]

    def table(self, layer: str, name: str) -> str:
        return f"{self.schemas[layer]}.{name}"


def settings(spark: SparkSession) -> Settings:
    schemas = {layer: spark.conf.get(f"niryat.{layer}") or layer for layer in ("bronze", "silver", "gold")}
    return Settings(landing=str(spark.conf.get("niryat.landing")), schemas=schemas)
