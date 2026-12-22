"""Turns a case into requests for the rules engine.

What nobody said yet is an open point. Each open point has a worst and a best value, so the engine can tell whether it
matters. Amounts are shares: the price of the product is 100, and a material that costs 30 % of it has the value 30.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from functools import cache
from typing import Any, Literal

from tradecore.hs import digits, in_range, matches_any
from tradecore.reference import load_rules

from niryat_api.assistant.case import UNNAMED_MATERIAL, Case, Material
from niryat_api.assistant.materials import is_vague
from niryat_api.domain.origin import MaterialInput, OriginCheckRequest

#: ``open`` leaves a value out where the engine can handle that, and says "worst" where it cannot.
View = Literal["worst", "best", "open"]
Point = Literal["grown", "imports", "material_origin", "materials", "material_code", "steps", "share", "rule"]

PRICE = Decimal(100)
#: The main material of a product never costs less than this, so nobody is asked if a tolerance of 10 % could help.
_MAIN_SHARE = Decimal(15)
#: Chapters whose goods are grown, caught or farmed.
_FARM_CHAPTERS = frozenset(f"{chapter:02d}" for chapter in range(1, 15))
FOOD_CHAPTERS = frozenset(f"{chapter:02d}" for chapter in range(1, 25))
_SALT = "2501"  # an ingredient that no rule for food limits
_FIBRE, _YARN, _WOVEN, _KNITTED = "520100", "520512", "520852", "600622"
_MADE = ["OTHER_SUBSTANTIAL"]
_MAKES_YARN = {"SPINNING", "EXTRUSION"}
_MAKES_FABRIC = {
    "WEAVING",
    "KNITTING_OR_CROCHETING",
    "TUFTING",
    "KNOTTING",
    "NONWOVEN_FORMATION",
    "FABRIC_FORMATION",
}
_MINOR_CODES = ["5204", "5401", "5804", "5806-5808", "4821", "8302", "8308", "9606", "9607"]
_MINOR_WORDS = ("lining", "lace", "label", "trim", "rib", "collar", "elastic", "thread", "patch")


@cache
def rules_for(code: str) -> tuple[dict[str, Any], ...]:
    """The rows of Annex 3-B for a product, selected the way the rules engine does it."""
    return tuple(rule for rule in load_rules() if in_range(digits(code), f"{rule['hsFrom']}-{rule['hsTo']}"))


def requirements(code: str) -> list[dict[str, Any]]:
    return [test for rule in rules_for(code) for option in rule["alternatives"] for test in option]


def _has_textile_code(code: str) -> bool:
    return "50" <= code[:2] <= "63"


def is_textile(code: str) -> bool:
    """Textiles with a rule about steps, such as spinning and weaving. Raw cotton and wool have simpler rules."""
    return _has_textile_code(code) and any(test["kind"] == "PROCESS" for test in requirements(code))


def needs_exact_steps(code: str) -> bool:
    """Textile rules name the steps. For other goods it is enough that they are really made in India."""
    options = [option for rule in rules_for(code) for option in rule["alternatives"]]
    return is_textile(code) or (
        bool(options) and all(any(t["kind"] == "PROCESS" for t in o) for o in options)
    )


def is_raw(code: str) -> bool:
    """Goods that are grown, caught, farmed or collected. They consist of themselves, not of other materials."""
    return code[:2] in _FARM_CHAPTERS or any(test["kind"] == "WO" for test in requirements(code))


def exact_steps(code: str) -> list[str]:
    """All steps that the rules of a product name."""
    sets = [steps for test in requirements(code) if test["kind"] == "PROCESS" for steps in test["anyOf"]]
    return sorted({step for steps in sets for step in steps})


def main_code(code: str) -> str:
    """The code of the ingredient that has to be grown, caught or farmed in India, or nothing."""
    if is_raw(code):
        return code[:6]
    listed = [c for t in requirements(code) if t["kind"] == "WO_MATERIALS" for c in t.get("codes") or []]
    return str(listed[0].partition("-")[0]) if listed else ""


def is_minor(material: Material) -> bool:
    """Zips, buttons, thread and lining can cost next to nothing. The main fabric cannot."""
    name = material.name.lower()
    by_code = bool(material.hs_code) and matches_any(material.hs_code, _MINOR_CODES)
    return is_vague(material) or by_code or any(word in name for word in _MINOR_WORDS)


def _is_textile_material(material: Material) -> bool:
    return _has_textile_code(material.hs_code) or any(
        w in material.name for w in ("yarn", "fabric", "fibre", "cotton")
    )


def _is_main_ingredient(case: Case, material: Material) -> bool:
    """ "Cashew nuts from Ghana" for cashew nuts: then it is clear where the main ingredient comes from."""
    main = main_code(case.hs_code)
    return bool(main) and bool(material.hs_code) and material.hs_code[: min(4, len(main))] == main[:4]


def steps_known(case: Case) -> bool:
    if case.operations is None:
        return False
    if set(case.operations) != {"OTHER_SUBSTANTIAL"} or not needs_exact_steps(case.hs_code):
        return True
    # "We make it" does not name the step. But if it was tapped, the question did name it, and the answer was no.
    return case.known_from.get("operations") == "tapped"


def materials_known(case: Case) -> bool:
    """Do we know what the product is made from? Otherwise an unnamed material stands in for the rest."""
    named = [m for m in case.materials if not is_vague(m)]
    if case.all_indian is True:
        return True
    if is_textile(case.hs_code):
        return any(_is_textile_material(m) and not is_minor(m) for m in named)
    has_vague = any(is_vague(m) for m in case.materials)
    return not has_vague and (
        any(m.origin == "other" for m in named) or (case.all_indian is False and bool(named))
    )


def main_ingredient_open(case: Case) -> bool:
    return (
        bool(main_code(case.hs_code))
        and case.wholly_obtained is None
        and not any(_is_main_ingredient(case, m) for m in case.materials)
    )


def _whole(material: MaterialInput) -> MaterialInput:
    """Imported shrimp are the whole product, so no tolerance for small amounts can help."""
    return material.model_copy(update={"weight_kg": PRICE})


class Production:
    """One reading of a case, with a chosen value for every open point."""

    def __init__(self, case: Case, view: View, chosen: Mapping[Point, View] | None = None) -> None:
        self._case = case
        self._view = view
        self._chosen = chosen or {}
        self._code = case.hs_code[:6]

    def _at(self, point: Point) -> View:
        return self._chosen.get(point, self._view)

    # --- materials --------------------------------------------------------------------------------------------------

    def _unknown_code(self, point: Point) -> str:
        """In the worst case a material has the code of the product itself, in the best case one of another chapter."""
        match self._at(point):
            case "worst":
                return self._code
            case "open":
                return self._code if is_textile(self._code) else self._code[:2]
            case "best":
                return "392690" if self._code[:2] != "39" else "732690"

    def _input(self, name: str, code: str, *, foreign: bool, value: Decimal = PRICE) -> MaterialInput:
        origin: Literal["ORIGINATING", "NON_ORIGINATING"] = "NON_ORIGINATING" if foreign else "ORIGINATING"
        return MaterialInput(name=name, hs_code=code, origin=origin, value=value if foreign else Decimal(0))

    def _indian(self) -> MaterialInput:
        """All other materials, if they are Indian. The ingredient that has to be grown here is listed on its own."""
        code = _SALT if main_code(self._code) else self._code[:2]
        return self._input("Indian materials", code, foreign=False)

    def _main(self) -> list[MaterialInput]:
        """The ingredient that has to be grown, caught or farmed in India."""
        case, code = self._case, main_code(self._code)
        is_grown = case.wholly_obtained
        if not code or (is_grown is None and not main_ingredient_open(case)):
            return []
        name = case.product_name.en or case.product or "Main ingredient"
        view = self._at("grown")
        if is_grown or (is_grown is None and view == "best"):
            grown = MaterialInput(name=name, hs_code=code, origin="WHOLLY_OBTAINED", value=Decimal(0))
            return [grown]
        if is_grown is None and view == "open":
            return [self._input(name, code[:2], foreign=True)]
        return [_whole(self._input(name, code, foreign=True))]

    def _named(self, material: Material) -> MaterialInput:
        view = self._at("material_origin")
        foreign = material.origin == "other" or (material.origin == "unknown" and view != "best")
        code = material.hs_code or self._unknown_code("materials" if is_vague(material) else "material_code")
        named = self._input(material.name, code, foreign=foreign)
        is_product = is_raw(self._code) and material.hs_code[:6] == self._code and material.share_pct is None
        return _whole(named) if foreign and is_product else named

    def _stand_in(self) -> MaterialInput:
        """What the product is made from, as long as nobody said it."""
        may_be_indian = self._case.all_indian is None and self._at("imports") == "best"
        if is_textile(self._code):
            # Even with "yes, we import something" the main yarn or fabric can be Indian.
            may_be_indian = may_be_indian or self._at("material_origin") == "best"
            name, code = self._start_material()
            return self._input(name, code, foreign=not may_be_indian)
        if may_be_indian:
            return self._indian()
        return self._input(UNNAMED_MATERIAL, self._unknown_code("materials"), foreign=True)

    def _start_material(self) -> tuple[str, str]:
        if steps_known(self._case):
            return start_material(self._case)
        return ("fibre", _FIBRE) if self._at("steps") == "best" else ("fabric", self._code)

    def _materials(self) -> list[MaterialInput]:
        case = self._case
        listed = [m for m in case.materials if not is_vague(m) or materials_known(case)]
        materials = [*self._main(), *map(self._named, listed)]
        if case.all_indian is True:
            materials.append(self._indian())
        elif not materials_known(case) and not is_raw(self._code):
            materials.append(self._stand_in())
        return materials or [self._indian()]

    # --- values and steps -------------------------------------------------------------------------------------------

    def _harm(self, material: MaterialInput) -> tuple[bool, int]:
        """Which foreign material hurts most: one that the rule limits, then the one closest to the product."""
        limits = [
            c for t in requirements(self._code) if t["kind"] == "MAX_VALUE" for c in t.get("codes") or []
        ]
        pairs = zip(material.hs_code, self._code, strict=False)
        shared = next((i for i, (a, b) in enumerate(pairs) if a != b), 6)
        return matches_any(material.hs_code, limits), shared

    def _with_values(self, materials: list[MaterialInput]) -> tuple[list[MaterialInput], bool]:
        """Puts shares on the foreign materials. The flag says whether they are complete."""
        whole = {m.name for m in materials if m.weight_kg is not None}
        foreign = [m for m in materials if m.origin == "NON_ORIGINATING"]
        if not foreign:
            return materials, True
        said = {m.name: m.share_pct for m in self._case.materials if m.share_pct is not None}
        if all(m.name in said for m in foreign):
            values = {m.name: Decimal(str(said[m.name])) for m in foreign}
        else:
            total, view = self._case.foreign_share_pct, self._at("share")
            if total is None and view == "open":
                return [m.model_copy(update={"value": Decimal(0)}) for m in materials], False
            values = dict.fromkeys((m.name for m in foreign), Decimal(0))
            if total is not None or view == "worst":
                worst = max(foreign, key=self._harm)
                values[worst.name] = PRICE if total is None else Decimal(str(total))
            else:
                minor = {m.name for m in self._case.materials if is_minor(m)} | {UNNAMED_MATERIAL}
                values |= {m.name: _MAIN_SHARE for m in foreign if m.name not in minor}
            values |= {m.name: PRICE for m in foreign if m.name in whole}
        return [m.model_copy(update={"value": values.get(m.name, Decimal(0))}) for m in materials], True

    def _with_weights(self, materials: list[MaterialInput]) -> list[MaterialInput]:
        """Rules for food limit weights. We only know them in the extreme cases."""
        view = self._at("share")
        if self._code[:2] not in FOOD_CHAPTERS or view == "open":
            return materials
        weight = PRICE if view == "worst" else Decimal(0)
        return [
            m.model_copy(update={"weight_kg": weight})
            if m.origin == "NON_ORIGINATING" and m.weight_kg is None
            else m
            for m in materials
        ]

    def _operations(self) -> list[str]:
        if steps_known(self._case):
            return list(self._case.operations or [])
        match self._at("steps"):
            case "open":
                return []
            case "worst":
                return ["PACKING"]
            case "best":
                return (
                    [*exact_steps(self._code), "OTHER_SUBSTANTIAL"]
                    if needs_exact_steps(self._code)
                    else _MADE
                )

    def request(self, rule_id: str = "") -> OriginCheckRequest:
        materials, has_values = self._with_values(self._materials())
        materials = self._with_weights(materials)
        has_weights = any(m.weight_kg is not None for m in materials)
        return OriginCheckRequest(
            hs_code=self._case.hs_code[:8],
            rule_id=rule_id or self._case.rule_id or None,
            ex_works_price=PRICE if has_values else None,
            fob_price=PRICE
            if has_values
            else None,  # never lower than ex works, so this is the strict reading
            net_weight_kg=PRICE if has_weights else None,
            materials=materials,
            operations=self._operations(),
        )


def start_material(case: Case) -> tuple[str, str]:
    """What a textile maker has to buy: whoever knits buys yarn, whoever only sews buys fabric."""
    steps = set(case.operations or [])
    if steps & _MAKES_YARN or "WADDING_FORMATION" in steps:
        return "fibre", _FIBRE
    if "YARN_DYEING" in steps and not steps & _MAKES_FABRIC:
        return "yarn", _YARN
    if steps & _MAKES_FABRIC:
        return "yarn", _YARN
    if steps & {
        "MAKING_UP",
        "EMBROIDERY",
        "DYEING",
        "PRINTING",
        "PRINTING_STANDALONE",
        "COATING",
        "LAMINATING",
    }:
        return "fabric", _KNITTED if case.hs_code[:2] in {"60", "61"} else _WOVEN
    return "fabric", case.hs_code[:6]


def production(case: Case) -> OriginCheckRequest | None:
    """The request behind the verdict of a case, or None without a product.

    "Qualifies" was proven with the worst values and "does not qualify" with the best ones. In between, what is open
    stays open, so that a saved product shows the same open points when it is checked again.
    """
    if len(case.hs_code) < 6:
        return None
    views: dict[str, View] = {"QUALIFIES": "worst", "DOES_NOT_QUALIFY": "best"}
    return Production(case, views.get(case.verdict, "open")).request()
