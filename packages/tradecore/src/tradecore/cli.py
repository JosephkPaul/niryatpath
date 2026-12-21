"""Command line for rebuilding the data. Run ``tradecore --help``."""

from __future__ import annotations

import argparse
import ssl
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from tradecore import comext, reference, sources
from tradecore.savings import calculate

ECB_DAILY = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
CACHE = Path(".cache/official")


def _client() -> object:
    import httpx
    import truststore

    # The operating system's certificate store also works behind a company proxy.
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return httpx.Client(timeout=120, follow_redirects=True, verify=context)


def fetch_official(_: argparse.Namespace) -> None:
    client = _client()

    def fetch(url: str, accept: str) -> bytes:
        response = client.get(url, headers={"Accept": accept, "Accept-Language": "eng"})  # type: ignore[attr-defined]
        response.raise_for_status()
        return bytes(response.content)

    for path in sources.fetch_all(CACHE, fetch):
        print(f"ok  {path.name}")


def build_reference(_: argparse.Namespace) -> None:
    for name, count in reference.build(CACHE, reference.data_dir() / "reference").items():
        print(f"{count:>7,}  {name}")


def fetch_trade(args: argparse.Namespace) -> None:
    client = _client()

    def fetch(url: str) -> str:
        response = client.get(url)  # type: ignore[attr-defined]
        response.raise_for_status()
        return str(response.text)

    codes = sorted({line["hs6"] for line in reference.load_lines("EU")})
    rows = (asdict(row) for row in comext.download(codes, fetch, since=args.since))
    count = reference.write_csv(reference.data_dir() / "reference" / reference.TRADE, rows)
    print(f"{count:>7,}  {reference.TRADE}")


def fetch_fx(_: argparse.Namespace) -> None:
    """Store the European Central Bank's latest euro reference rates."""
    text = _client().get(ECB_DAILY).text  # type: ignore[attr-defined]
    day, rows = "", []
    for node in ET.fromstring(text).iter():  # noqa: S314 - fixed, trusted URL over TLS
        day = node.attrib.get("time", day)
        if currency := node.attrib.get("currency"):
            rows.append({"rate_date": day, "currency": currency, "per_eur": node.attrib["rate"]})
    print(reference.write_csv(reference.data_dir() / "reference" / reference.FX, rows), "currencies for", day)


def build_marts(_: argparse.Namespace) -> None:
    from tradecore import marts

    for name, count in marts.build(reference.data_dir()).items():
        print(f"{count:>7,}  {name}")


def lookup(args: argparse.Namespace) -> None:
    """Show what the agreement does for one product."""
    code = args.code.replace(" ", "")
    lines = [line for line in reference.load_lines("EU") if line["code"].startswith(code)]
    for line in lines[: args.limit]:
        report = calculate(
            code=line["code"],
            base_rate=line["base_rate"],
            category=line["staging"],
            value=Decimal(args.value),
            entry_into_force=args.eif,
            gsp_entries=reference.load_gsp(),
            quantities={"kg": Decimal(args.kg)} if args.kg else None,
        )
        print(f"\n{line['code']}  {line['full_description']}")
        print(
            f"  Normal duty {report.mfn}; today you pay {report.today_payable:,.2f} EUR ({report.baseline})"
        )
        print(f"  {report.staging.explanation}")
        for year in report.years:
            print(
                f"  Year {year.year} ({year.starts.year}): {year.duty_text:>8}  saves {year.saving:,.2f} EUR"
            )
    print(
        f"\n{len(lines)} matching lines. Source: Annex 2-A of the India-EU FTA (signed text, not yet in force)."
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tradecore", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, handler: Callable[[argparse.Namespace], None], text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text)
        command.set_defaults(handler=handler)
        return command

    add("fetch-official", fetch_official, "download the treaty and the GSP regulation, checksums verified")
    add("build-reference", build_reference, "parse the official documents into data/reference")
    trade = add("fetch-trade", fetch_trade, "download EU import statistics from Eurostat")
    trade.add_argument("--since", type=int, default=2023)
    add("fetch-fx", fetch_fx, "download the ECB euro reference rates")
    add("build-marts", build_marts, "build the analytical tables with DuckDB")
    show = add("lookup", lookup, "show the duty saving for a product code")
    show.add_argument("code", help="HS or CN code, for example 610910")
    show.add_argument("--value", default="100000", help="shipment value in EUR")
    show.add_argument("--kg", help="net weight, needed for duties charged by weight")
    show.add_argument("--limit", type=int, default=3)
    show.add_argument("--eif", type=date.fromisoformat, default=date(2027, 6, 1))

    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args.handler(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
