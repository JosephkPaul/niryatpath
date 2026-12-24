"""Rules for the data, written once. The Databricks pipeline turns them into expectations, open-source Spark into filters."""

from __future__ import annotations

from collections.abc import Mapping

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

Rules = Mapping[str, str]

TARIFF_LINES: Rules = {
    "code_has_8_digits": "code RLIKE '^[0-9]{8}$'",
    "hs6_belongs_to_code": "hs6 = SUBSTRING(code, 1, 6)",
    "treatment_is_known": "treatment IN ('duty_free', 'phased', 'reduced', 'quota', 'excluded', 'gsp_level')",
    "duty_is_plausible": "mfn_pct IS NULL OR mfn_pct BETWEEN 0 AND 1000",
    "page_is_known": "source_page > 0",
}
IMPORTS: Rules = {
    "hs6_has_6_digits": "hs6 RLIKE '^[0-9]{6}$'",
    "year_is_plausible": "year BETWEEN 2000 AND 2100",
    "value_is_positive": "value_eur >= 0",
}
ANSWERS: Rules = {
    "has_an_id": "event_id IS NOT NULL",
    "time_is_plausible": "event_time BETWEEN TIMESTAMP'2026-01-01' AND current_timestamp() + INTERVAL 1 DAY",
    "outcome_is_known": "outcome IN ('answered', 'clarify', 'refused', 'approval', 'fallback')",
    "cost_is_not_negative": "cost_usd >= 0",
}
NOTES: Rules = {
    "has_text": "LENGTH(text) > 0",
    "confidence_is_known": "confidence IN ('official', 'mixed', 'secondary')",
}
PASSAGES: Rules = {
    "belongs_to_a_document": "id LIKE CONCAT(document_id, '/_%')",
    "text_has_a_version": "LENGTH(made_from) > 0",
    "has_a_place": "LENGTH(TRIM(place)) > 0",
    "has_text": "LENGTH(TRIM(text)) > 0",
    "can_be_opened": "link LIKE 'https://%'",
    "page_is_plausible": "page IS NULL OR page > 0",
}
#: For a whole document. A half-loaded one stops the run: an answer must not rest on an agreement with missing articles.
LIBRARY: Rules = {
    "all_passages_arrived": "passages = expected_passages",
    "all_places_arrived": "SIZE(missing_places) = 0",
    "no_text_twice": "repeated = 0",
}

BROKEN = "broken_rules"


def broken_rules(rules: Rules) -> Column:
    """The names of the rules that a row breaks. A rule that gives NULL counts as broken."""
    checks = [F.when(~F.coalesce(F.expr(rule), F.lit(False)), F.lit(name)) for name, rule in rules.items()]
    return F.array_compact(F.array(*checks))


def checked(rows: DataFrame, rules: Rules) -> DataFrame:
    return rows.withColumn(BROKEN, broken_rules(rules))


def good(rows: DataFrame) -> DataFrame:
    return rows.where(F.size(BROKEN) == 0).drop(BROKEN)


def bad(rows: DataFrame) -> DataFrame:
    """Rows for the quarantine table, where a person can look at them. They are never lost silently."""
    return rows.where(F.size(BROKEN) > 0)
