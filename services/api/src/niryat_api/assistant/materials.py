"""HS codes for materials that people name in everyday words."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from niryat_api.assistant.case import UNNAMED_MATERIAL, Material
from niryat_api.search.products import ProductHit, ProductSearch
from niryat_api.search.text import tokenize

#: The product search ranks finished goods first ("leather" finds leather clothing). For the materials that exporters buy
#: most, this table names the code that is meant. The search confirms that the code exists and gives its official name.
_USUAL_CODES = {
    "yarn": "520512",
    "cotton yarn": "520512",
    "polyester yarn": "540233",
    "viscose yarn": "551011",
    "nylon yarn": "540231",
    "silk yarn": "500400",
    "wool yarn": "510710",
    "linen yarn": "530610",
    "fabric": "520852",
    "cotton fabric": "520852",
    "woven fabric": "520852",
    "knitted fabric": "600622",
    "cotton knitted fabric": "600622",
    "knitted cotton fabric": "600622",
    "polyester fabric": "540761",
    "viscose fabric": "540822",
    "silk fabric": "500720",
    "wool fabric": "511211",
    "linen fabric": "530911",
    "sewing thread": "540110",
    "fibre": "550320",
    "raw cotton": "520100",
    "cotton": "520100",
    "zip": "960711",
    "button": "960621",
    "lining": "540761",
    "lace": "580421",
    "buckle": "830890",
    "metal fittings": "830249",
    "leather": "410792",
    "shoe soles": "640620",
    "gold": "710812",
    "silver": "710691",
    "diamonds": "710239",
    "gemstones": "710399",
    "steel sheet": "721933",
    "aluminium": "760612",
    "copper": "740911",
    "brass": "740921",
    "plastic granules": "390210",
    "rubber": "400122",
    "dyes": "320416",
    "active ingredient": "294200",
    "clay": "250700",
    "glaze": "320720",
    "bearings": "848210",
    "motor": "850140",
    "electronic parts": "854239",
    "brake parts": "870830",
    "engine parts": "840999",
    "wood": "440799",
    "paper": "480256",
    "sugar": "170199",
    "palm oil": "151190",
}
#: Words that name no material yet, so no search can find a code for them.
_TOO_VAGUE = frozenset({UNNAMED_MATERIAL, "parts", "chemicals"})
#: Knitted garments are made of knitted fabric, so plain "fabric" means that one there.
_KNITTED_GARMENTS = ("60", "61")


@dataclass(frozen=True, slots=True)
class CodeFound:
    """The code of a material, or the closest products if none of them is a clear match."""

    code: str = ""
    candidates: tuple[ProductHit, ...] = ()


def is_vague(material: Material) -> bool:
    return material.name in _TOO_VAGUE and not material.hs_code


def _is_clear(name: str, hits: Sequence[ProductHit]) -> bool:
    """The best hit has all the words, and the second one belongs to the same heading."""
    words = set(tokenize(name))
    if not hits or not words:
        return False
    named = set(tokenize(f"{hits[0].product.name} {hits[0].product.keywords}"))
    return words <= named and all(hit.product.hs6[:4] == hits[0].product.hs6[:4] for hit in hits[:2])


async def find_code(products: ProductSearch, name: str, product_code: str) -> CodeFound:
    """Looks a material up. Only a clear match gets a code, because the code can decide the verdict."""
    if name == "fabric" and product_code.startswith(_KNITTED_GARMENTS):
        name = "knitted fabric"
    usual = _USUAL_CODES.get(name.lower(), "")
    if usual and products.get(usual):
        return CodeFound(usual)
    hits = await products.search(name, 3)
    return CodeFound(hits[0].product.hs6) if _is_clear(name, hits) else CodeFound(candidates=tuple(hits))
