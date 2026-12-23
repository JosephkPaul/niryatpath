"""What stands on a paper, word for word.

Rules fill it from a PDF with real text, and a model fills it from a picture. Every value is still a string "as
written". ``facts.py`` turns the strings into facts and checks them, so both ways get the same checks.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from niryat_api.media.schemas import DocumentKind


class _Form(BaseModel):
    """Every field has to be there, even if it stays empty. Otherwise a small model skips what it should look for."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class Line(_Form):
    """One product in the table of an invoice, or one line of a note."""

    description: str = ""
    hs_code: str = ""
    quantity: str = ""
    unit_price: str = ""
    amount: str = ""


class Ingredient(_Form):
    name: str = ""
    country: str = ""
    share_of_price: str = ""


class Paper(_Form):
    """The order of the fields matters: a model writes down the text first and then picks the values out of it."""

    text: str = Field(default="", description="All text in the picture, line by line, exactly as written")
    is_handwritten: bool = Field(default=False, description="True if the text is written by hand")
    kind: DocumentKind = "other"
    invoice_number: str = ""
    invoice_date: str = Field(default="", description="As written")
    seller_name: str = Field(default="", description="The exporter, seller or shipper")
    seller_address: str = ""
    buyer_name: str = Field(default="", description="The buyer, importer or consignee")
    buyer_address: str = ""
    iec: str = Field(default="", description="Importer Exporter Code (IEC) of the exporter, 10 characters")
    destination: str = Field(default="", description="The country or the city that the goods go to")
    currency: str = ""
    total_value: str = Field(default="", description="The total value of all goods in money, as written")
    net_weight: str = Field(default="", description="The total net weight with its unit, as written")
    lines: list[Line] = Field(default_factory=list, description="The goods, one entry for each")
    materials: list[Ingredient] = Field(
        default_factory=list, description="Only if the paper says what the goods are made from"
    )
    product_in_photo: str = Field(
        default="", description="Only for a photo of goods: what they are, in a few plain English words"
    )


def join(papers: list[Paper]) -> Paper:
    """The pages of one document. Names stand on the first page, totals on the last one."""
    first = papers[0].model_copy(deep=True)
    for page in papers[1:]:
        first.text += f"\n\n{page.text}"
        first.is_handwritten = first.is_handwritten or page.is_handwritten
        first.lines += page.lines
        first.materials += page.materials
        for name in ("total_value", "net_weight"):
            setattr(first, name, getattr(page, name) or getattr(first, name))
        for name in Paper.model_fields:
            if isinstance(value := getattr(page, name), str) and not getattr(first, name):
                setattr(first, name, value)
        if first.kind == "other":
            first.kind = page.kind
    return first
