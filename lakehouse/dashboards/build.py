"""Writes ``markets.lvdash.json``. A dashboard is a JSON file, and this small script keeps it readable.

    python lakehouse/dashboards/build.py

You can also change the dashboard in the browser and bring it back with ``databricks bundle generate dashboard``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FILE = Path(__file__).with_name("markets.lvdash.json")
GREEN = "#0b6b57"

DATASETS = {
    "totals": """
SELECT
  SUM(yearly_saving_eur) / 1e6 AS saving_million_eur,
  COUNT_IF(yearly_saving_eur > 0) AS products_with_a_saving,
  SUM(india_eur) / 1e9 AS imports_billion_eur
FROM opportunity""",
    "sectors": """
SELECT sector, SUM(yearly_saving_eur) / 1e6 AS saving_million_eur
FROM chapter_summary
GROUP BY sector""",
    "products": """
SELECT
  o.hs6,
  COALESCE(n.name, 'HS ' || o.hs6) AS product,
  s.sector,
  o.today_pct,
  o.fta_year1_pct,
  o.india_eur / 1e6 AS imports_million_eur,
  o.yearly_saving_eur / 1e6 AS saving_million_eur,
  o.top_rival
FROM opportunity AS o
INNER JOIN chapter_summary AS s ON o.chapter = s.chapter
LEFT JOIN product_names AS n ON o.hs6 = n.hs6
ORDER BY o.yearly_saving_eur DESC
LIMIT 200""",
    "days": "SELECT event_date, answers, answered_share, helpful_share, cost_usd FROM assistant_daily",
}


def widget(name: str, dataset: str, fields: list[str], spec: dict[str, Any]) -> dict[str, Any]:
    query = {
        "datasetName": dataset,
        "fields": [{"name": field, "expression": f"`{field}`"} for field in fields],
        "disaggregated": True,
    }
    return {"name": name, "queries": [{"name": "main_query", "query": query}], "spec": spec}


def frame(title: str, description: str = "") -> dict[str, Any]:
    shown = {"title": title, "showTitle": True}
    return shown | ({"description": description, "showDescription": True} if description else {})


def number(name: str, field: str, title: str) -> dict[str, Any]:
    encodings = {"value": {"fieldName": field, "displayName": title}}
    spec = {"version": 2, "widgetType": "counter", "encodings": encodings, "frame": frame(title)}
    return widget(name, "totals", [field], spec)


def chart(
    kind: str, name: str, dataset: str, x: dict[str, Any], y: dict[str, Any], title: str
) -> dict[str, Any]:
    spec = {
        "version": 3,
        "widgetType": kind,
        "encodings": {"x": x, "y": y},
        "frame": frame(title),
        "mark": {"colors": [GREEN]},
    }
    return widget(name, dataset, [x["fieldName"], y["fieldName"]], spec)


def axis(field: str, title: str, scale: str, **options: Any) -> dict[str, Any]:
    return {"fieldName": field, "displayName": title, "scale": {"type": scale, **options}}


def table(name: str, dataset: str, columns: dict[str, str], title: str) -> dict[str, Any]:
    encodings = {"columns": [{"fieldName": field, "displayName": shown} for field, shown in columns.items()]}
    spec = {"version": 2, "widgetType": "table", "encodings": encodings, "frame": frame(title)}
    return widget(name, dataset, list(columns), spec)


def page(name: str, title: str, *rows: tuple[int, list[dict[str, Any]]]) -> dict[str, Any]:
    """Every row is (height, widgets). The page is 6 columns wide, and the widgets of a row share it."""
    layout, top = [], 0
    for height, widgets in rows:
        width = 6 // len(widgets)
        for number_, item in enumerate(widgets):
            position = {"x": number_ * width, "y": top, "width": width, "height": height}
            layout.append({"widget": item, "position": position})
        top += height
    return {"name": name, "displayName": title, "layout": layout, "pageType": "PAGE_TYPE_CANVAS"}


def text(name: str, *lines: str) -> dict[str, Any]:
    return {"name": name, "multilineTextboxSpec": {"lines": list(lines)}}


def dashboard() -> dict[str, Any]:
    day = axis("event_date", "Day", "temporal")
    return {
        "datasets": [
            {"name": name, "displayName": name, "queryLines": sql.strip().splitlines(keepends=True)}
            for name, sql in DATASETS.items()
        ],
        "pages": [
            page(
                "markets",
                "Markets",
                (
                    2,
                    [
                        text(
                            "about",
                            "## Where the agreement saves duty\n",
                            "Duty that EU buyers would save in the first year, if they buy the same Indian goods as in the"
                            " latest trade data. An upper estimate: some goods are already free of duty.",
                        )
                    ],
                ),
                (
                    3,
                    [
                        number("saving", "saving_million_eur", "Saving per year, million euro"),
                        number("products", "products_with_a_saving", "Products with a saving"),
                        number("imports", "imports_billion_eur", "EU imports from India, billion euro"),
                    ],
                ),
                (
                    8,
                    [
                        chart(
                            "bar",
                            "sectors",
                            "sectors",
                            axis("saving_million_eur", "Million euro per year", "quantitative"),
                            axis("sector", "Sector", "categorical", sort={"by": "x-reversed"}),
                            "Saving per sector",
                        )
                    ],
                ),
                (
                    10,
                    [
                        table(
                            "top",
                            "products",
                            {
                                "hs6": "HS code",
                                "product": "Product",
                                "sector": "Sector",
                                "today_pct": "Duty today, %",
                                "fta_year1_pct": "Duty in year 1, %",
                                "imports_million_eur": "Imports, million euro",
                                "saving_million_eur": "Saving, million euro",
                                "top_rival": "Strongest rival",
                            },
                            "The 200 products that save most",
                        )
                    ],
                ),
            ),
            page(
                "assistant",
                "Assistant",
                (
                    6,
                    [
                        chart(
                            "line",
                            "answers",
                            "days",
                            day,
                            axis("answers", "Answers", "quantitative"),
                            "Answers per day",
                        )
                    ],
                ),
                (
                    6,
                    [
                        chart(
                            "line",
                            "helpful",
                            "days",
                            day,
                            axis("helpful_share", "Share of ratings", "quantitative"),
                            "How many ratings say that an answer helped",
                        ),
                        chart(
                            "line",
                            "cost",
                            "days",
                            day,
                            axis("cost_usd", "US dollars", "quantitative"),
                            "Cost of the models",
                        ),
                    ],
                ),
            ),
        ],
    }


def content() -> str:
    return json.dumps(dashboard(), indent=2) + "\n"


if __name__ == "__main__":
    FILE.write_text(content(), encoding="utf-8", newline="\n")
    print(f"{FILE} is written.")
