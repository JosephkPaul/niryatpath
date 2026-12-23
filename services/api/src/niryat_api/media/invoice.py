"""Finds the facts of an invoice or a packing list in a PDF with real text. Rules only, no model."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from niryat_api.assistant.understanding.facts import iec_in
from niryat_api.media.layout import Cell, Sheet
from niryat_api.media.numbers import currency_in, date_in, kilos_in, numbers_in
from niryat_api.media.paper import Line, Paper
from niryat_api.media.schemas import DocumentKind


def _label(words: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{words})(?![\w'’])[\s.:#-]*", re.IGNORECASE)


_NO = r"(?:no|nos|number|num|nr)\b\.?|#"
_INVOICE_NO = _label(rf"(?:invoice|inv)\.?\s*(?:{_NO})")
_OTHER_NO = _label(rf"(?:packing list|p/?l|order|ref(?:erence)?|certificate)\.?\s*(?:{_NO})")
_INVOICE_DATE = _label(rf"(?:invoice|inv)\.?\s*(?:(?:{_NO})\s*(?:&|and|/)\s*)?(?:date|dt)")
_DATE = _label(r"(?<!due )(?<!order )(?<!lut )(?<!delivery )(?<!shipment )(?<!lading )(?:date|dated|dt)")
_BUYER = (
    _label(r"importer|buyer|bill(?:ed)? to|sold to|customer"),
    _label(r"consignee|ship(?:ped)? to|deliver to|notify(?: party)?"),
)
_SELLER = (_label(r"exporter|seller|shipper|supplier|beneficiary|consignor"), _label(r"manufacturer|from"))
_DESTINATION = (
    _label(r"(?:country|place|port) of (?:final )?destination|final destination|destination country"),
    _label(r"destination|port of discharge|place of delivery"),
)
_IEC = _label(r"IEC(?:\s*code)?(?:\s*(?:no|number))?")
_CURRENCY = _label(r"currency")
_NET_WEIGHT = _label(r"(?:total\s*)?net+\.?\s*(?:wt|weight)|n\.\s?w")
_TOTALS = (
    _label(
        r"grand total|total (?:invoice |order )?(?:value|amount)|invoice (?:total|value|amount)|amount (?:payable|chargeable)|net payable"
    ),
    _label(r"total (?:cif|cfr|c&f|cip|dap|ddp)(?: value)?"),
    _label(r"total (?:fob|exw|fca)(?: value)?"),
    _label(r"total(?!\s*(?:net|gross|weight|qty|quantity|packages|pkgs|cartons|boxes|pieces|no|tax))"),
)

#: Lines of an address block that are no address.
_NUMBERS_OF_FIRM = re.compile(
    r"^(?:gst|iec|pan|cin|tel|phone|ph|mob|fax|e-?mail|web|www|vat|eori|contact|state code|lut|ad code)\b|@",
    re.IGNORECASE,
)
#: The start of the next box on the paper.
_NEXT_BOX = re.compile(
    r"^(?:(?:tax |commercial |proforma |export )?invoice|inv\b|date\b|dated|buyer|consignee|importer|exporter|seller|shipper|supplier"
    r"|bill(?:ed)? to|ship(?:ped)? to|sold to|notify|(?:port|country|place|terms|mode|date) of|terms\b|payment|delivery terms|vessel"
    r"|pre-?carriage|final dest|destination|description|marks|s(?:l|r)?\.? ?no|hsn?\b|qty|quantity|total|net w|gross w|currency"
    r"|packing list|(?:buyer.?s )?order|other ref|reference|incoterm|bank|packages|iec)",
    re.IGNORECASE,
)
_LABEL_WITH_COLON = re.compile(r"[A-Z][\w .&'/]{2,30}:")
_COMPANY = re.compile(
    r"\b(?:pvt|ltd|limited|llp|exports|exporters|industries|enterprises?|traders|textiles|mills|overseas|international|& co|company)\b",
    re.IGNORECASE,
)

_KINDS: tuple[tuple[DocumentKind, re.Pattern[str]], ...] = (
    ("packing_list", re.compile(r"\bpacking (?:list|slip)\b", re.IGNORECASE)),
    ("bill_of_materials", re.compile(r"\bbill of materials?\b", re.IGNORECASE)),
    ("certificate", re.compile(r"\bcertificate\b", re.IGNORECASE)),
    ("invoice", re.compile(r"\binvoice\b", re.IGNORECASE)),
    ("order", re.compile(r"\b(?:purchase|sales|work) order\b|\border confirmation\b", re.IGNORECASE)),
)


def read_invoice(sheet: Sheet) -> Paper:
    table = _find_table(sheet)
    lines = table.lines if table else []
    seller = _party(sheet, _SELLER) or _letterhead(sheet)
    buyer = _party(sheet, _BUYER)
    return Paper(
        text=sheet.text,
        kind=_kind(sheet),
        invoice_number=_number(sheet),
        invoice_date=_value(
            sheet, (_INVOICE_DATE, _INVOICE_NO, _DATE), lambda text: date_in(text) is not None
        ),
        seller_name=seller[0] if seller else "",
        seller_address=", ".join(seller[1:]),
        buyer_name=buyer[0] if buyer else "",
        buyer_address=", ".join(buyer[1:]),
        iec=iec_in(sheet.text)
        or _value(sheet, (_IEC,), lambda text: bool(re.fullmatch(r"[A-Z0-9]{10}", text))),
        destination=_value(sheet, _DESTINATION, lambda text: bool(re.search(r"[A-Za-z]{3}", text))),
        currency=_value(sheet, (_CURRENCY,), lambda text: bool(currency_in(text)))
        or (table.currency if table else ""),
        total_value=_total(sheet, table),
        net_weight=_net_weight(sheet, table),
        lines=lines,
    )


def _kind(sheet: Sheet) -> DocumentKind:
    """The title stands at the top, in large letters or alone. "Certificate" further down is only a remark."""
    top = "\n".join(cell.text for row in sheet.rows[:8] for cell in row)
    found = [(match.start(), kind) for kind, words in _KINDS if (match := words.search(top))]
    return min(found)[1] if found else "other"


# --- a value next to its label ------------------------------------------------------------------------------------------


def _near(sheet: Sheet, cell: Cell, rest: str) -> Iterator[str]:
    """Where people look for the value: after the label, right of it, below it."""
    yield rest.strip()
    yield from (other.text for other in sheet.right_of(cell)[:1])
    yield from (other.text for other in sheet.below(cell, most=2))


def _value(sheet: Sheet, labels: tuple[re.Pattern[str], ...], fits: Callable[[str], bool]) -> str:
    for label in labels:
        for cell, match in sheet.find(label):
            for text in _near(sheet, cell, cell.text[match.end() :]):
                if text and fits(text):
                    return text
    return ""


_ID = re.compile(r"(?=[\w/.-]*\d)[A-Za-z0-9][\w/.-]*(?: ?/ ?[\w-]+)*")


def _number(sheet: Sheet) -> str:
    """Of the invoice, or on another paper its own number."""
    for label in (_INVOICE_NO, _OTHER_NO):
        for cell, match in sheet.find(label):
            for text in _near(sheet, cell, cell.text[match.end() :]):
                found = _ID.match(
                    re.sub(r"^\W*(?:&|and)?\s*(?:date|dt)\b[\s.:]*", "", text, flags=re.IGNORECASE)
                )
                if found and not date_in(found[0]):
                    return found[0].rstrip(".-/")
    return ""


def _starts_box(text: str) -> bool:
    return bool(_NEXT_BOX.match(text) or _LABEL_WITH_COLON.match(text))


# --- names and addresses ------------------------------------------------------------------------------------------------


def _party(sheet: Sheet, labels: tuple[re.Pattern[str], ...]) -> list[str]:
    """The name and the lines of the address."""
    for label in labels:
        for cell, match in sheet.find(label):
            if match.start() > 3:
                continue  # inside a sentence, such as "goods remain property of the seller"
            block = _block(sheet, cell, cell.text[match.end() :])
            if block and not re.match(r"same as|as above|to (?:the )?order", block[0], re.IGNORECASE):
                return block
    return []


def _block(sheet: Sheet, cell: Cell, rest: str) -> list[str]:
    rest = re.sub(r"^\(.*?\)|^(?:name|and|&|address|\W)+", "", rest, flags=re.IGNORECASE).strip()
    right = next(iter(sheet.right_of(cell)), None)
    under = list(sheet.below(cell, most=8))
    has_text_under = bool(under) and not _starts_box(under[0].text)
    lines = [rest] if rest else []
    if not rest and right and not _starts_box(right.text) and (":" in cell.text or not has_text_under):
        lines = [right.text]
        under = list(sheet.below(right, most=8))
    for other in under:
        if _starts_box(other.text) or len(lines) == 7:
            break
        if not _NUMBERS_OF_FIRM.search(other.text):
            lines.append(other.text)
    return [re.sub(r"^(?:to|m/s)\b[\s.,:]*", "", line, flags=re.IGNORECASE) for line in lines]


def _letterhead(sheet: Sheet) -> list[str]:
    """Without a label the exporter is the firm at the top of the paper."""
    for row in sheet.rows[:4]:
        for cell in row:
            if _COMPANY.search(cell.text) and not _starts_box(cell.text):
                return [cell.text, *_block(sheet, cell, "")]
    return []


# --- the table of goods -------------------------------------------------------------------------------------------------

_COLUMNS = {
    "description": re.compile(
        r"\b(?:description|particulars|goods|product|item(?! no)|commodity)\b", re.IGNORECASE
    ),
    "hs_code": re.compile(r"\b(?:hsn?|h\.s\.?|hts|cn|tariff)\b", re.IGNORECASE),
    "quantity": re.compile(r"\b(?:qty|quantity|pcs|pieces)\b", re.IGNORECASE),
    "unit_price": re.compile(r"\b(?:rate|unit price|price)\b", re.IGNORECASE),
    "net_weight": re.compile(r"\bnet+\b|\bn\.? ?w\b", re.IGNORECASE),
    "gross_weight": re.compile(r"\bgross\b|\bg\.? ?w\b", re.IGNORECASE),
    "amount": re.compile(r"\b(?:amount|value|total)\b", re.IGNORECASE),
}
_END_OF_TABLE = re.compile(
    r"^(?:sub-?\s?total|total|grand total|amount|in words|declaration|we (?:hereby )?declare|bank|terms|freight|insurance|discount"
    r"|taxable|igst|less|add|e\. ?& ?o|net w|gross w|country of|note|remarks)",
    re.IGNORECASE,
)


@dataclass
class Table:
    header: dict[str, Cell]
    lines: list[Line]
    currency: str
    #: The row with the totals, if it follows the goods directly.
    totals: dict[str, str]
    net_weights: list[str]


def _find_table(sheet: Sheet) -> Table | None:
    for row in sheet.rows:
        header: dict[str, Cell] = {}
        for cell in row:
            name = next(
                (n for n, words in _COLUMNS.items() if n not in header and words.search(cell.text)), None
            )
            if name:
                header[name] = cell
        if len(header) >= 2 and ("description" in header or "hs_code" in header):
            return _read_table(sheet, header, row[0].row)
    return None


def _column(header: dict[str, Cell], cell: Cell) -> str:
    """The column whose title is closest. Numbers often stand at the right edge of a column, words at the left."""

    def distance(title: Cell) -> float:
        if min(title.right, cell.right) > max(title.left, cell.left):
            return 0.0
        return min(abs(title.left - cell.left), abs(title.right - cell.right))

    return min(header, key=lambda name: distance(header[name]))


def _read_table(sheet: Sheet, header: dict[str, Cell], start: int) -> Table:
    titles = " ".join(cell.text for cell in sheet.rows[start])
    table = Table(header, [], "", {}, [])
    for row in sheet.rows[start + 1 :]:
        values: dict[str, str] = {}
        for cell in row:
            name = _column(header, cell)
            values[name] = f"{values[name]} {cell.text}" if name in values else cell.text
        if any(_END_OF_TABLE.match(cell.text) for cell in row):
            table.totals = values
            break
        if not any(
            re.search(r"\d", values.get(name, "")) for name in ("hs_code", "quantity", "amount", "net_weight")
        ):
            if not table.lines:
                titles += " " + " ".join(cell.text for cell in row)  # the second line of the titles
            elif more := values.get("description"):
                table.lines[-1].description += f" {more}"
            continue
        table.lines.append(Line(**{name: values.get(name, "") for name in Line.model_fields}))
        table.net_weights.append(values.get("net_weight", ""))
    for line in table.lines:
        line.description = re.sub(r"^\d+[.)]?\s+", "", line.description)  # the number of the line
    table.currency = currency_in(titles)
    return table


# --- totals -------------------------------------------------------------------------------------------------------------


def _total(sheet: Sheet, table: Table | None) -> str:
    for label in _TOTALS:
        for cell, match in sheet.find(label):
            if match.start() > 3:
                continue
            row = [cell.text[match.end() :], *(other.text for other in sheet.right_of(cell))]
            amount = next((text for text in reversed(row) if _is_money(text)), "")
            has_amounts = bool(currency_in(" ".join([cell.text, *row]))) or (
                table is not None and "amount" in table.header
            )
            if amount and has_amounts:
                return f"{currency_in(' '.join([cell.text, *row]))} {numbers_text(amount)}".strip()
    return ""


def _is_money(text: str) -> bool:
    return bool(numbers_in(text)) and not re.search(
        r"\b(?:kgs?|pcs|nos|ctns?|cartons|pieces|sets)\b", text, re.IGNORECASE
    )


def numbers_text(text: str) -> str:
    """The last number in a text, as written."""
    found = re.findall(r"\d[\d.,']*", text)
    return found[-1].rstrip(".,") if found else ""


def _net_weight(sheet: Sheet, table: Table | None) -> str:
    if table and "net_weight" in table.header:
        title = table.header["net_weight"].text
        unit = next(iter(re.findall(r"\b(?:kgs?|mts?|tonnes?)\b", title, re.IGNORECASE)), "")
        if total := numbers_text(table.totals.get("net_weight", "")):
            return f"{total} {unit}"
        weights = [kilos_in(f"{weight} {unit}") for weight in table.net_weights if weight]
        if len(weights) == 1:
            return f"{table.net_weights[0]} {unit}"
    return _value(
        sheet, (_NET_WEIGHT,), lambda text: bool(re.match(r"\W*\d", text)) and kilos_in(text) is not None
    )
