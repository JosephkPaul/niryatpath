"""Runs the SQL files of this package: on DuckDB here, or on a SQL warehouse when the console is a Databricks App.

The files are written once in the Databricks dialect. sqlglot translates them for DuckDB.
"""

from __future__ import annotations

import os
import threading
from functools import lru_cache
from importlib.resources import files
from typing import Any, Protocol

import pandas as pd
import streamlit as st
from tradecore.reference import data_dir

TABLES = {
    "opportunity": "marts/opportunity.csv.gz",
    "chapter_summary": "marts/chapter_summary.csv.gz",
    "product_names": "knowledge/product_names.csv",
}


def sql_text(name: str) -> str:
    return files("niryat_console").joinpath("sql", f"{name}.sql").read_text(encoding="utf-8")


class Warehouse(Protocol):
    def query(self, name: str, parameters: dict[str, Any]) -> pd.DataFrame: ...


class DuckDb:
    """The published marts, read from their files."""

    def __init__(self) -> None:
        import duckdb

        self._db = duckdb.connect()
        self._lock = threading.Lock()  # Streamlit runs every visitor in a thread
        for table, file in TABLES.items():
            path = (data_dir() / file).as_posix()
            header = self._db.read_csv(path, all_varchar=True, sample_size=1).columns
            # Codes start with zeros ("0306"), so they must never be read as numbers.
            types = ", ".join(f"'{name}': 'VARCHAR'" for name in ("hs6", "chapter") if name in header)
            source = f"read_csv('{path}', types = {{{types}}})"
            self._db.execute(f"CREATE TABLE {table} AS SELECT * FROM {source}")  # noqa: S608 - our own file names

    def query(self, name: str, parameters: dict[str, Any]) -> pd.DataFrame:
        with self._lock:
            return self._db.execute(_translated(name), parameters).df()


class DatabricksSql:
    """The gold tables in Unity Catalog. The app signs in with its own service principal.

    Every query opens its own connection. A connection that stays open for days ends when its session or its token does,
    and the answers are cached for an hour anyway.
    """

    def __init__(self, warehouse_id: str) -> None:
        from databricks.sdk.core import Config, oauth_service_principal

        config = Config()
        self._address: dict[str, Any] = {
            "server_hostname": config.host.removeprefix("https://"),
            "http_path": f"/sql/1.0/warehouses/{warehouse_id}",
            "credentials_provider": lambda: oauth_service_principal(config),
            "catalog": os.environ.get("NIRYAT_CATALOG", "niryat"),
            "schema": os.environ.get("NIRYAT_SCHEMA", "gold"),
        }

    def query(self, name: str, parameters: dict[str, Any]) -> pd.DataFrame:
        from databricks import sql

        with sql.connect(**self._address) as connection, connection.cursor() as cursor:
            cursor.execute(sql_text(name), parameters)
            return cursor.fetchall_arrow().to_pandas()


@lru_cache
def _translated(name: str) -> str:
    import sqlglot

    return sqlglot.transpile(sql_text(name), read="databricks", write="duckdb")[0]


@st.cache_resource
def warehouse() -> Warehouse:
    warehouse_id = os.environ.get("DATABRICKS_WAREHOUSE_ID")
    return DatabricksSql(warehouse_id) if warehouse_id else DuckDb()


@st.cache_data(ttl=3600, show_spinner="Asking the warehouse")
def query(name: str, **parameters: Any) -> pd.DataFrame:
    return warehouse().query(name, parameters)
