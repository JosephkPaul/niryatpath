import json
from collections.abc import Mapping
from datetime import date

import pytest
from tradecore import watch

RSS = """\ufeff<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>News</title>
<item><title>EU and India sign landmark Free Trade Agreement</title><link>https://example.eu/ip_26_2838</link>
<pubDate>Wed, 16 Dec 2026 00:00:00 +0100</pubDate></item>
<item><title>EU and Chile discuss trade & raw materials</title><link>https://example.eu/chile</link>
<pubDate>Tue, 15 Dec 2026 00:00:00 +0100</pubDate></item>
<item><title>Old talks on the India trade agreement</title><link>https://example.eu/old</link>
<pubDate>Tue, 01 Sep 2026 00:00:00 +0100</pubDate></item></channel></rss>"""

LAW = {
    "32026R2538": "Regulation imposing an anti-dumping duty on certain steel originating in India",
    "32026D2689": "Decision on maritime security in the West Indian Ocean",
    "32026R2700": "Regulation amending the rules of the carbon border adjustment mechanism",
}


def _sparql() -> str:
    rows = [
        {"celex": {"value": k}, "date": {"value": "2026-11-17"}, "title": {"value": v}}
        for k, v in LAW.items()
    ]
    return json.dumps({"results": {"bindings": rows}})


@pytest.mark.parametrize(
    ("title", "topics"),
    [
        ("India-EU FTA: what exporters should know", ("agreement",)),
        ("Regulation (EU) 2026/1 amending the Combined Nomenclature", ("tariff-codes",)),
        ("Anti-dumping duty on tyres from China", ()),
        ("Naval operation in the Indian Ocean under the trade agreement", ()),
        ("Official controls on okra and curry leaves from India", ("food-safety",)),
    ],
)
def test_topics(title: str, topics: tuple[str, ...]) -> None:
    assert watch.topics_of(title) == topics


def test_collect_keeps_relevant_items_and_survives_a_broken_source() -> None:
    failures: list[str] = []

    def fetch(url: str, parameters: Mapping[str, str]) -> str:
        if url == watch.EU_LAW:
            assert '"2026-11-01"' in parameters["query"]
            return _sparql()
        if "pib.gov.in" in url:
            return "<html>Maintenance"
        return RSS

    items = watch.collect(fetch, date(2026, 11, 1), lambda source, error: failures.append(source))
    assert [(item.source, item.topics) for item in items] == [
        ("EUR-Lex", ("trade-defence",)),
        ("EUR-Lex", ("carbon-border",)),
        ("European Commission", ("agreement",)),
    ]
    assert items[0].url.endswith("CELEX:32026R2538")
    assert failures == ["Press Information Bureau of India"]
    assert len({item.id for item in items}) == 3


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("R&D and T&T; trade", "R&D and T&T; trade"),
        ("Caf&eacute;&nbsp;trade", "Café trade"),
        ("Duty < 5 % \x02trade", "Duty < 5 % trade"),
        ("Fish &amp; tariff &#8211; quota", "Fish & tariff – quota"),
    ],
)
def test_feeds_with_mistakes_are_still_read(written: str, read: str) -> None:
    rss = f"<rss><channel><item><title>India trade agreement: {written}</title><link>https://example.in/1</link></item></channel></rss>"
    assert [item.title for item in watch.read_feed("PIB", rss)] == [f"India trade agreement: {read}"]
