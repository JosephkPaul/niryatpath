"""The language of Annex 3-B: from legal wording to requirements a machine can check.

A rule is a list of alternatives; a product qualifies if it meets every requirement of any one of them
(Annex 3-A, Note 2, paragraphs 3 and 4). Example::

    "CTH and MaxNOM 50 % (EXW); or Min QVC 55 % (FOB)."
    -> [[CTH, MAX_NOM 50], [MIN_QVC 55]]

Two safety valves keep the output honest:

* ``MANUAL`` marks wording we cannot express exactly, so the engine asks for a human check.
* ``relief`` records an exception ("however, ... may be used"). A failed requirement that has a relief
  becomes "needs review" instead of "does not qualify".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

#: Processing steps an exporter can declare, with the words that signal them in the annex.
PROCESS_WORDS: tuple[tuple[str, str], ...] = (
    ("PRINTING_STANDALONE", r"printing \(as standalone operation\)"),
    ("TWO_FINISHING_OPERATIONS", r"at least two other main preparatory or finishing operations"),
    ("NONWOVEN_FORMATION", r"non-?woven (?:fabric )?formation|nonwoven techniques|nonwoven process"),
    ("MAKING_UP", r"making[- ]up"),
    ("SPINNING", r"\bspinning"),
    ("EXTRUSION", r"extrusion"),
    ("WEAVING", r"weaving"),
    ("KNITTING_OR_CROCHETING", r"knitting|crocheting"),
    ("TUFTING", r"tufting"),
    ("KNOTTING", r"knotting"),
    ("EMBROIDERY", r"embroider(?:y|ing)"),
    ("YARN_DYEING", r"yarn dyeing"),
    ("DYEING", r"(?<!yarn )dyeing"),
    ("PRINTING", r"printing(?! \(as standalone)"),
    ("COATING", r"coating"),
    ("LAMINATING", r"laminating"),
    ("FLOCKING", r"flocking"),
    ("METALISING", r"metali[sz]ing"),
    ("RUBBERISING", r"rubberising"),
    ("CALENDERING", r"^calendering"),
    ("TWISTING", r"twisting"),
    ("TEXTURING", r"\btexturing"),
    ("GIMPING", r"gimping"),
    ("MECHANICAL_OPERATION", r"any mechanical operation"),
    ("WADDING_FORMATION", r"wadding formation"),
    ("FABRIC_FORMATION", r"(?<!woven )(?<!nonwoven )fabric formation"),
    ("CHEMICAL_REACTION", r"chemical reaction"),
    ("BIOTECH_PROCESSING", r"biotechnological processing"),
    ("ISOMER_SEPARATION", r"isomer separation"),
    ("MIXING_BLENDING", r"mixing and blending"),
    ("DISTILLATION", r"distillation"),
    ("MELT_AND_POUR", r"melt and pour"),
    ("SMELTING", r"smelting"),
    ("REFINING", r"\brefining"),
    ("METAL_SEPARATION", r"electrolytic, thermal or chemical separation"),
    ("ELECTROLYTIC_TREATMENT", r"thermal or electrolytic treatment"),
    ("HPHT_GROWTH", r"high pressure high temperature"),
    ("CVD_GROWTH", r"chemical vapour deposition"),
    ("DIFFUSION", r"undergo a diffusion"),
)

#: HS headings behind the words "fabric" and "yarn". Our reading: the annex does not list them.
FABRIC_CODES = [
    "5007",
    "5111-5113",
    "5208-5212",
    "5309-5311",
    "5407-5408",
    "5512-5516",
    "58",
    "5903",
    "5907",
    "60",
]
YARN_CODES = ["5004-5006", "5106-5110", "5204-5207", "5306-5308", "5401-5406", "5508-5511"]

_PCT = r"(?P<pct>\d+(?:\.\d+)?)\s*%"
_SHIFT = r"(?P<shift>CC|CTH|CTSH)"
_VALUE_CAP = re.compile(
    rf"(?:the|their) (?:total )?value of (?:all )?(?:the )?(?P<what>.*?)\s?used does not exceed {_PCT} of the EXW"
    r" or (?P<fob>\d+(?:\.\d+)?)\s*% of the FOB of the product",
    re.IGNORECASE,
)
_WEIGHT_CAP = re.compile(
    rf"the (?:total )?weight of non-originating materials(?: of (?P<what>.+?))? used does not exceed {_PCT}"
    r" of the weight of the product",
    re.IGNORECASE,
)
_WHOLLY = re.compile(
    r"(?:Production in which )?(?:all )?(?:the )?materials of (?P<what>.+?) (?:used )?are wholly obtained",
    re.IGNORECASE,
)
_FLOUR = re.compile(
    r"non-originating materials of headings 10\.06, 11\.01 to 11\.08 used are milled", re.IGNORECASE
)


@dataclass(slots=True)
class Requirement:
    """One test. Which fields matter depends on ``kind``."""

    kind: str
    pct: float | None = None
    pct_fob: float | None = None
    codes: list[str] = field(default_factory=list)
    any_of: list[list[str]] = field(default_factory=list)
    relief: str = ""
    text: str = ""

    def as_dict(self) -> dict[str, Any]:
        named = {
            "pct": self.pct,
            "pctFob": self.pct_fob,
            "codes": self.codes,
            "anyOf": self.any_of,
            "relief": self.relief,
            "text": self.text,
        }
        return {
            "kind": self.kind,
            **{key: value for key, value in named.items() if value not in (None, [], "")},
        }


#: Annex 3-A, Note 6(e): "printing as standalone operation" only counts below this share of foreign material.
PRINTING_VALUE_CAP = Requirement(
    "MAX_VALUE",
    pct=50,
    pct_fob=45,
    text="All non-originating materials together: at most 50 % of EXW or 45 % of FOB (Annex 3-A, Note 6)",
)


def tidy_rule(text: str) -> str:
    """Drop footnote markers glued to the text ("(FOB)1 2.") and normalise spacing."""
    text = re.sub(r"(?<!chapter)(?<!heading)(?<=[)a-zA-Z.;])\s?\d(?:\s\d)?(?=[.;]?\s*$)", "", text)
    text = re.sub(r"(?<=\))\s?\d(?:\s\d)?(?=[.;])", "", text)
    return re.sub(r"\s+", " ", text).strip()


def hs_codes_in(text: str) -> list[str]:
    """HS codes named in a phrase. Ranges are kept as ``"1101-1108"``."""
    found: list[str] = []
    pattern = r"(\d{4}\.\d{2}|\d{2}\.\d{2}|\d{4})(?:\s+to\s+(\d{4}\.\d{2}|\d{2}\.\d{2}|\d{4}))?"
    for low, high in re.findall(pattern, text):
        found.append(f"{low.replace('.', '')}-{high.replace('.', '')}" if high else low.replace(".", ""))
    for group in re.findall(r"chapters?\s+((?:\d{1,2}(?:,\s*|\s+and\s+|\s+or\s+|\b)?)+)", text):
        found.extend(number.zfill(2) for number in re.findall(r"\d{1,2}", group))
    return found


def _process_combinations(text: str) -> list[list[str]]:
    """Expand "weaving or knitting combined with making-up" to every accepted set of steps."""
    lowered = text.lower().strip(" .;")
    preceded = re.fullmatch(r"(.+?) preceded by (.+)", lowered)
    # "weaving or with knitting and making-up": making-up is a further step, not one more choice.
    joints = r"\s+combined with\s+|\s+and\s+(?=making[- ]up)"
    phrases = [preceded[2], preceded[1]] if preceded else re.split(joints, lowered)
    combinations: list[list[str]] = [[]]
    for phrase in phrases:
        steps = [code for code, pattern in PROCESS_WORDS if re.search(pattern, phrase)]
        if not steps:
            return []
        combinations = [[*combo, step] for combo in combinations for step in steps if step not in combo]
    return combinations


def parse_requirement(text: str) -> Requirement:
    """Classify one self-contained requirement."""
    part = text.strip(" .;,–")
    if part == "WO" or part.lower().startswith("all animals of chapter"):
        return Requirement("WO", text=part)
    if match := re.fullmatch(rf"MaxNOM\s*{_PCT}\s*\(EXW\)", part):
        return Requirement("MAX_NOM", pct=float(match["pct"]), text=part)
    if match := re.fullmatch(rf"Min QVC\s*{_PCT}\s*\(FOB\)", part):
        return Requirement("MIN_QVC", pct=float(match["pct"]), text=part)
    if match := re.fullmatch(_SHIFT, part):
        return Requirement(match["shift"], text=part)
    if match := re.fullmatch(rf"{_SHIFT},? except from (?P<what>.+)", part):
        relief = ""
        if "assemblies" in match["what"]:
            relief = (
                "Only uppers already fixed to a sole are excluded. Loose soles, insoles and heels are fine."
            )
        codes = hs_codes_in(match["what"])
        return Requirement(match["shift"] if codes else "MANUAL", codes=codes, relief=relief, text=part)
    if _FLOUR.match(part):
        relief = "Rice, flour or starch that was milled or processed in India or the EU does not count here."
        return Requirement("MAX_WEIGHT", pct=20, codes=["1006", "1101-1108"], relief=relief, text=part)
    if match := _WHOLLY.fullmatch(part):
        codes = hs_codes_in(match["what"])
        return Requirement("WO_MATERIALS" if codes else "MANUAL", codes=codes, text=part)
    if match := _WEIGHT_CAP.fullmatch(part):
        return Requirement(
            "MAX_WEIGHT", float(match["pct"]), codes=hs_codes_in(match["what"] or ""), text=part
        )
    if match := _VALUE_CAP.fullmatch(part):
        what = match["what"].lower()
        codes = YARN_CODES if "yarn" in what else FABRIC_CODES if "fabric" in what else []
        return Requirement("MAX_VALUE", float(match["pct"]), float(match["fob"]), list(codes), text=part)
    if part.lower() == "production from non-originating materials of any heading":
        return Requirement("ANY_HEADING", text=part)
    if combinations := _process_combinations(part):
        return Requirement("PROCESS", any_of=combinations, text=part)
    return Requirement("MANUAL", text=part)


def _split_conditions(text: str) -> list[str]:
    """Break "X, provided that Y" and "CTH and MaxNOM ..." into the tests that must all pass."""
    if match := re.fullmatch(rf"{_SHIFT} and (?P<rest>(?:MaxNOM|Min QVC) .+)", text):
        return [match["shift"], match["rest"]]
    if match := re.fullmatch(r"Embroidering in which (?P<cap>the value of .+)", text):
        cap = re.sub(r"materials of any heading, except that of the product,", "materials", match["cap"])
        return ["Embroidering", cap]
    parts = re.split(r",? (?:and )?provided that (?=the |all )", text, maxsplit=1)
    return [p for p in parts if p]


def _parse_alternative(chunk: str) -> list[Requirement]:
    exception = re.search(r"[.,;]? however[,:]?\s+(?P<relief>.+)$", chunk, re.IGNORECASE)
    relief, main = "", chunk
    if exception:
        relief, main = exception["relief"].strip(" .;"), chunk[: exception.start()]
        # "CTH, however, gauze ... may be used, and MaxNOM 50 % (EXW)": the cap is not part of the exception.
        if cap := re.search(r",? and ((?:MaxNOM|Min QVC) .+)$", relief):
            relief, main = relief[: cap.start()], f"{main} and {cap[1]}"
    requirements = [parse_requirement(p) for p in _split_conditions(main)]
    if relief:
        requirements[0].relief = relief
    if any("PRINTING_STANDALONE" in steps for r in requirements for steps in r.any_of):
        requirements.append(PRINTING_VALUE_CAP)
    return requirements


def parse_alternatives(text: str) -> list[list[Requirement]]:
    """Parse a whole rule."""
    tidy = tidy_rule(text)
    if match := re.match(r"(?P<head>.+?),? provided that: ?– (?P<items>.+)", tidy):
        items = re.split(r";(?: and)? – ", match["items"])
        return [[parse_requirement(match["head"]), *(parse_requirement(item) for item in items)]]
    joined = re.sub(r";\s+however", ", however", tidy)
    chunks = (re.sub(r"^or\s+", "", c).strip(" .;") for c in re.split(r";\s*(?:or\s+)?", joined))
    return [_parse_alternative(chunk) for chunk in chunks if chunk]
