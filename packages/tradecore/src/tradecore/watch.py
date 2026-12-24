"""Watches official sources for news that could change our answers.

The watcher only reports. A person reads each item in the back office, updates notes or data where needed, and decides
whether exporters should see it.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from email.utils import parsedate_to_datetime
from functools import partial

#: Gets (url, query parameters) and returns the text of the page.
Fetch = Callable[[str, Mapping[str, str]], str]

EU_LAW = "https://publications.europa.eu/webapi/rdf/sparql"
FEEDS = {
    "European Commission": "https://policy.trade.ec.europa.eu/node/2/rss_en",
    "Press Information Bureau of India": "https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
}

_INDIA = re.compile(r"\bindia\b|\bindian\b(?! ocean)", re.I)
#: These rules apply to exporters of every country, so the text does not have to name India.
_GENERAL = {
    "gsp": r"generali[sz]ed (scheme of )?(tariff )?preferences|978/2012",
    "carbon-border": r"carbon border adjustment",
    "deforestation": r"deforestation",
    "tariff-codes": r"combined nomenclature",
}
_ABOUT_INDIA = {
    "agreement": r"(free )?trade agreement|\bfta\b",
    "trade-defence": r"anti-?dumping|countervailing|anti-?subsidy|safeguard",
    "food-safety": r"2019/1793|official controls|residue|aflatoxin|salmonella",
    "origin": r"rules of origin|registered exporter",
    "duty": r"import dut|customs dut|tariff",
}


@dataclass(frozen=True, slots=True)
class Item:
    source: str
    url: str
    title: str
    published_on: date | None
    topics: tuple[str, ...]

    @property
    def id(self) -> str:
        return hashlib.sha256(self.url.encode()).hexdigest()[:32]


def topics_of(title: str) -> tuple[str, ...]:
    """What an item is about. Empty if it has nothing to do with exports from India to the EU."""
    rules = _GENERAL | _ABOUT_INDIA if _INDIA.search(title) else _GENERAL
    return tuple(topic for topic, pattern in rules.items() if re.search(pattern, title, re.I))


def eu_law_query(since: date) -> str:
    """New EU acts by title. The Publications Office answers SPARQL, the query language for linked data."""
    words = "|".join(["india", *_GENERAL.values()]).replace("\\", "\\\\")
    return f"""PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?celex ?date ?title WHERE {{
  ?work cdm:resource_legal_id_celex ?celex ; cdm:work_date_document ?date .
  ?text cdm:expression_belongs_to_work ?work ; cdm:expression_title ?title ;
        cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> .
  FILTER(?date >= "{since.isoformat()}"^^<http://www.w3.org/2001/XMLSchema#date>)
  FILTER(REGEX(STR(?celex), "^[23]"))
  FILTER(REGEX(STR(?title), "{words}", "i"))
}} ORDER BY DESC(?date) LIMIT 100"""


def read_eu_law(answer: str) -> Iterator[Item]:
    for row in json.loads(answer)["results"]["bindings"]:
        title = " ".join(row["title"]["value"].split())
        if topics := topics_of(title):
            url = f"https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{row['celex']['value']}"
            yield Item("EUR-Lex", url, title, date.fromisoformat(row["date"]["value"]), topics)


def repair_xml(text: str) -> str:
    """Feeds written by hand contain a bare "&" or "<", HTML entities or control characters, which XML forbids."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufeff]", "", text)
    text = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", text)
    return re.sub(r"<(?![A-Za-z/!?])", "&lt;", text)


def read_feed(source: str, rss: str) -> Iterator[Item]:
    if "<rss" not in rss[:2000]:
        # Some sites show a web page to machines that they do not know. We accept that and try again tomorrow.
        raise ValueError("a web page came back instead of a feed")
    for entry in ET.fromstring(repair_xml(rss)).iter("item"):  # noqa: S314 - official feeds over TLS
        title = " ".join(html.unescape(entry.findtext("title") or "").split())
        url = (entry.findtext("link") or "").strip()
        if url.startswith("https://") and (topics := topics_of(title)):
            stamp = entry.findtext("pubDate")
            yield Item(source, url, title, parsedate_to_datetime(stamp).date() if stamp else None, topics)


def collect(fetch: Fetch, since: date, failed: Callable[[str, Exception], None]) -> list[Item]:
    """Ask every source. One that does not answer is reported through ``failed`` and does not stop the others."""

    def eu_law() -> Iterable[Item]:
        parameters = {"query": eu_law_query(since), "format": "application/sparql-results+json"}
        return read_eu_law(fetch(EU_LAW, parameters))

    def feed(source: str) -> Iterable[Item]:
        return read_feed(source, fetch(FEEDS[source], {}))

    readers: dict[str, Callable[[], Iterable[Item]]] = {"EUR-Lex": eu_law}
    readers |= {source: partial(feed, source) for source in FEEDS}
    found: dict[str, Item] = {}
    for source, read in readers.items():
        try:
            found |= {item.id: item for item in read()}
        except Exception as error:  # a source can answer with anything
            failed(source, error)
    return [item for item in found.values() if item.published_on is None or item.published_on >= since]
