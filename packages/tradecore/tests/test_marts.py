"""The SQL must agree with the Python staging code, line by line."""

from decimal import Decimal

import pytest
from tradecore import marts, reference
from tradecore.duty import parse_duty
from tradecore.staging import rate_in_year

pytest.importorskip("duckdb")


@pytest.fixture(scope="module")
def db():  # type: ignore[no-untyped-def]
    import sqlglot

    connection = marts.connect(reference.data_dir())
    for table, sql in marts.statements(reference.data_dir() / "sql"):
        translated = sqlglot.transpile(sql, read="databricks", write="duckdb")[0]
        connection.execute(f"CREATE TABLE {table} AS {translated}")
    return connection


def test_sql_staging_matches_python(db) -> None:  # type: ignore[no-untyped-def]
    rows = db.execute(
        "SELECT t.staging, d.mfn_pct, d.agreement_year, d.fta_pct FROM duty_timeline d "
        "JOIN tariff_lines_eu t USING (line_id) "
        "WHERE d.is_simple = 1 AND t.staging IN ('A', 'B3', 'B5', 'B7', 'TR of 30 %', 'X') "
        "GROUP BY ALL"
    ).fetchall()
    assert len(rows) > 500
    for staging, mfn, year, actual in rows:
        expected, _ = rate_in_year(parse_duty(str(mfn)), staging, year)
        assert Decimal(str(actual)) == pytest.approx(expected.ad_valorem, abs=Decimal("0.001")), (
            staging,
            mfn,
            year,
        )


def test_opportunity_has_one_row_per_product_and_sane_scores(db) -> None:  # type: ignore[no-untyped-def]
    total, distinct, low, high = db.execute(
        "SELECT COUNT(*), COUNT(DISTINCT hs6), MIN(score), MAX(score) FROM opportunity"
    ).fetchone()
    assert total == distinct > 5000
    assert 0 <= low <= high <= 100


def test_market_shares_never_exceed_one(db) -> None:  # type: ignore[no-untyped-def]
    assert db.execute("SELECT COUNT(*) FROM trade_position WHERE share > 1.0001 OR share < 0").fetchone() == (
        0,
    )


def test_chapter_totals_reconcile_with_products(db) -> None:  # type: ignore[no-untyped-def]
    chapters, products = db.execute(
        "SELECT (SELECT SUM(india_eur) FROM chapter_summary), (SELECT SUM(india_eur) FROM opportunity)"
    ).fetchone()
    assert chapters == pytest.approx(products, rel=1e-6)
