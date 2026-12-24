"""A tiny stand-in for the runtime of Lakeflow pipelines, so that the real pipeline files run on open-source Spark.

It collects what the files declare and then builds everything once, in the order in which tables read each other. Streams
become batches and Auto Loader becomes a normal file read. What it cannot show: incremental updates, checkpoints and speed.
"""

from __future__ import annotations

import re
import runpy
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

from niryat_lakehouse import history, quality, transforms
from pyspark.sql import DataFrame, SparkSession

Query = Callable[[], DataFrame]


class NotReadyError(Exception):
    """The query reads a table that does not exist yet."""


class _Files:
    """``spark.readStream.format("cloudFiles")`` as a batch read."""

    def __init__(self, spark: SparkSession) -> None:
        self._spark, self._options, self._schema = spark, {}, None

    def option(self, name: str, value: Any) -> _Files:
        self._options[name] = value
        return self

    def schema(self, schema: str) -> _Files:
        self._schema = schema
        return self

    def load(self, path: str) -> DataFrame:
        schema = self._schema or self._options["cloudFiles.schemaHints"]
        reader = self._spark.read.format(self._options["cloudFiles.format"]).schema(
            f"{schema}, _rescued_data STRING"
        )
        for name, value in self._options.items():
            if not name.startswith("cloudFiles.") and name != "rescuedDataColumn":
                reader = reader.option(name, value)
        return reader.option("recursiveFileLookup", True).option("enforceSchema", True).load(path)


class _Reader:
    def __init__(self, pipeline: Pipeline) -> None:
        self._pipeline = pipeline

    def format(self, name: str) -> Any:
        real = self._pipeline.real
        return _Files(real) if name == "cloudFiles" else real.read.format(name)

    def table(self, name: str) -> DataFrame:
        return self._pipeline.table(name)


class _Spark:
    """The ``spark`` that a pipeline file sees."""

    def __init__(self, pipeline: Pipeline, conf: dict[str, str]) -> None:
        self.conf = types.SimpleNamespace(get=conf.get)
        self.read = self.readStream = _Reader(pipeline)
        self._pipeline = pipeline

    def sql(self, statement: str) -> DataFrame:
        return self._pipeline.sql(statement)


class Pipeline:
    def __init__(self, spark: SparkSession, conf: dict[str, str]) -> None:
        self.real, self.conf = spark, conf
        self.queries: dict[str, Query] = {}
        self.views: set[str] = set()
        self.steps: list[tuple[str, Callable[[], None]]] = []
        self.rules: dict[str, dict[str, str]] = {}
        self.streaming_tables: set[str] = set()
        self._ready: dict[str, DataFrame | None] = {}

    # --- what a pipeline file calls as ``dp`` --------------------------------------------------------------------------
    def module(self) -> types.ModuleType:
        dp = types.ModuleType("pyspark.pipelines")
        dp.table = dp.materialized_view = self._define(view=False)
        dp.temporary_view = self._define(view=True)
        dp.expect_all_or_drop = self._expect
        dp.expect_all_or_fail = self._demand
        dp.create_streaming_table = lambda name, **_: self.streaming_tables.add(name)
        dp.create_auto_cdc_flow = self._auto_cdc
        dp.create_auto_cdc_from_snapshot_flow = self._auto_cdc_from_snapshot
        return dp

    def _define(self, view: bool) -> Callable[..., Callable[[Query], Query]]:
        def decorator(name: str, **_: Any) -> Callable[[Query], Query]:
            def register(query: Query) -> Query:
                assert name not in self.queries, f"{name} is defined twice"
                self.queries[name] = query
                if view:
                    self.views.add(name)
                return query

            return register

        return decorator

    def _expect(self, rules: dict[str, str]) -> Callable[[Query], Query]:
        def decorator(query: Query) -> Query:
            def filtered() -> DataFrame:
                rows = query()
                for rule in rules.values():
                    rows = rows.where(rule)
                return rows

            return filtered

        return decorator

    def _demand(self, rules: dict[str, str]) -> Callable[[Query], Query]:
        def decorator(query: Query) -> Query:
            def complete() -> DataFrame:
                rows = query()
                assert quality.bad(quality.checked(rows, rules)).count() == 0, f"rows break {list(rules)}"
                return rows

            return complete

        return decorator

    def _auto_cdc(self, target: str, source: str, keys: list[str], sequence_by: Any, **options: Any) -> None:
        assert target in self.streaming_tables, "the target must be created first"
        assert options["stored_as_scd_type"] == 1

        def apply() -> None:
            rows = self.table(source).withColumn("_order", sequence_by)
            newest = transforms.newest(rows, keys, "_order")
            newest.drop("_order", *options["except_column_list"]).write.format("delta").saveAsTable(target)

        self.steps.append((target, apply))

    def _auto_cdc_from_snapshot(
        self, target: str, source: Callable[[Any], Any], keys: list[str], **options: Any
    ) -> None:
        assert target in self.streaming_tables, "the target must be created first"
        assert options["stored_as_scd_type"] == 2
        source(None)  # like Lakeflow, which asks once before it has built any table

        def apply() -> None:
            version = None
            while (snapshot := source(version)) is not None:
                rows, version = snapshot
                history.record_snapshot(
                    rows.selectExpr("*", f"DATE'{version}' AS _day"), target, keys[0], "_day"
                )

        self.steps.append((target, apply))

    # --- the run ------------------------------------------------------------------------------------------------------
    def table(self, name: str) -> DataFrame:
        if name not in self._ready:
            raise NotReadyError(name)
        return self._ready[name] or self.real.table(name)

    def sql(self, statement: str) -> DataFrame:
        for schema in (self.conf[f"niryat.{layer}"] for layer in ("bronze", "silver", "gold")):
            for name in re.findall(rf"\b{schema}\.\w+", statement):
                self.table(name)
        return self.real.sql(statement)

    def load(self, *files: Path) -> None:
        import pyspark

        module, real = self.module(), sys.modules.get("pyspark.pipelines")
        sys.modules["pyspark.pipelines"] = module
        old = getattr(pyspark, "pipelines", None)
        pyspark.pipelines = module
        try:
            for file in files:
                if file.suffix == ".py":
                    runpy.run_path(str(file), init_globals={"spark": _Spark(self, self.conf)})
                else:
                    self._load_sql(file.read_text(encoding="utf-8"))
        finally:
            if real is not None:
                sys.modules["pyspark.pipelines"] = real
            if old is not None:
                pyspark.pipelines = old

    def _load_sql(self, text: str) -> None:
        for name, value in self.conf.items():
            text = text.replace(f"${{{name}}}", value)
        for name, query in re.findall(
            r"CREATE OR REFRESH MATERIALIZED VIEW (\S+).*?\nAS (SELECT.*?);", text, re.DOTALL
        ):
            self.queries[name] = lambda query=query: self.sql(query)

    def run(self) -> None:
        waiting: dict[str, Callable[[], None]] = {name: self._build(name) for name in self.queries} | dict(
            self.steps
        )
        while waiting:
            before = len(waiting)
            for name, step in list(waiting.items()):
                try:
                    step()
                except NotReadyError:
                    continue
                self._ready.setdefault(name, None)
                del waiting[name]
            assert len(waiting) < before, f"these tables wait for each other: {sorted(waiting)}"

    def _build(self, name: str) -> Callable[[], None]:
        def build() -> None:
            rows = self.queries[name]()
            if name in self.views:
                self._ready[name] = rows
            else:
                rows.write.format("delta").saveAsTable(name)

        return build
