"""Command line for rebuilding the data. Run ``tradecore --help``."""

from __future__ import annotations

import argparse
import ssl
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from tradecore import comext, library, reference, sources
from tradecore.savings import calculate

ECB_DAILY = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"


def _client() -> object:
    import httpx
    import truststore

    # The operating system's certificate store also works behind a company proxy.
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return httpx.Client(timeout=120, follow_redirects=True, verify=context)


def _shared() -> Path:
    """The folder that all stages use. A clone without one gets its own."""
    return library.shared_dir() or reference.data_dir().parent / "shared"


def library_status(args: argparse.Namespace) -> None:
    """Show for every document whether our copy is there, unchanged and searchable."""
    shared = _shared()
    passages = Counter(p.document_id for p in library.load_document_passages(shared, args.agreement))
    reasons = library.why_not_searchable(shared, args.agreement)

    def state(document: library.Document) -> str:
        if not document.file:
            return "only linked"
        path = library.path_of(document, shared)
        if not path.is_file():
            return "not downloaded, run: tradecore library fetch"
        try:
            sources.verify(document, path.read_bytes())
        except sources.ChecksumError as error:
            return str(error)
        if not document.is_searched:
            return (
                "not searched" if document.may_be_shown else "not searched, the publisher has to agree first"
            )
        return reasons.get(document.id) or f"{passages[document.id]:,} passages"

    for document in library.load_documents(args.agreement):
        print(f"{document.id:<28}{state(document)}")
    print(f"{passages.total():,} passages, {shared}")


def library_fetch(args: argparse.Namespace) -> None:
    """Download the documents that are missing. Files that are there stay as they are."""
    client, shared = _client(), _shared()

    def download(url: str, accept: str) -> bytes:
        # The Publications Office knows languages by three letters.
        response = client.get(url, headers={"Accept": accept, "Accept-Language": "eng"})  # type: ignore[attr-defined]
        response.raise_for_status()
        return bytes(response.content)

    failed = 0
    for document, error in sources.fetch_missing(library.load_documents(args.agreement), shared, download):
        print(f"failed  {document.file}: {error}" if error else f"ok      {document.file}")
        failed += error is not None
    if failed:
        sys.exit(f"{failed} files are still missing in {shared}")
    print(f"Nothing is missing in {shared}")


def library_build(args: argparse.Namespace) -> None:
    """Cut the documents into passages, so that they can be searched and cited by article and page."""
    from tradecore.documents import build

    shared = _shared()
    count = build.build(shared, args.agreement, lambda document, n: print(f"{n:>7,}  {document.id}"))
    print(f"{count:>7,}  passages in {library.index_path(shared, args.agreement)}")


def build_reference(_: argparse.Namespace) -> None:
    files = sources.checked_files(reference.DOCUMENTS, _shared())
    for name, count in reference.build(files, reference.data_dir() / "reference").items():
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

    def add(
        name: str,
        handler: Callable[[argparse.Namespace], None],
        text: str,
        to: argparse._SubParsersAction[argparse.ArgumentParser] = commands,
    ) -> argparse.ArgumentParser:
        command = to.add_parser(name, help=text)
        command.set_defaults(handler=handler)
        return command

    documents = commands.add_parser("library", help="the official documents in the shared folder")
    actions = documents.add_subparsers(dest="action", required=True)
    for name, handler, text in (
        ("status", library_status, "show which documents are there and searchable"),
        ("fetch", library_fetch, "download what is missing, checksums verified"),
        ("build", library_build, "cut the documents into passages for search"),
    ):
        add(name, handler, text, to=actions).add_argument("--agreement", default=library.AGREEMENT)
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
    try:
        args.handler(args)
    except (sources.ChecksumError, FileNotFoundError) as error:
        sys.exit(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
