"""Works out what is still missing, and asks for it only if the answer can change the result.

The rules engine decides origin. This module turns a case into questions for the engine: once with the best and once with
the worst value of every open point. If both give the same verdict, the point does not matter and nobody is asked.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from itertools import batched
from typing import Any

from sqlalchemy import select

from niryat_api.assistant.case import (
    UNNAMED_MATERIAL,
    Case,
    CaseFacts,
    Choice,
    Material,
    NextQuestion,
    Suggestion,
    Topic,
    Verdict,
    merge,
)
from niryat_api.assistant.materials import find_code, is_vague
from niryat_api.assistant.production import (
    FOOD_CHAPTERS,
    Point,
    Production,
    View,
    is_raw,
    is_textile,
    main_ingredient_open,
    materials_known,
    production,
    requirements,
    rules_for,
    start_material,
    steps_known,
)
from niryat_api.assistant.questions import (
    FIND_OUT,
    ask_grown,
    ask_imports,
    ask_material_code,
    ask_material_origin,
    ask_materials,
    ask_rule,
    ask_share,
    ask_steps,
    product_words,
)
from niryat_api.assistant.schemas import Fact, ToolResult
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.assistant.understanding.places import country_name
from niryat_api.database.models import Opportunity
from niryat_api.domain.origin import OriginCheckRequest
from niryat_api.language import Text
from niryat_api.search.products import ProductHit
from niryat_api.search.text import tokenize
from niryat_api.services import Services

__all__ = [
    "OriginFinding",
    "ask_product",
    "ask_statement_details",
    "examine_origin",
    "production",
    "suggestions",
    "with_assumptions",
]


@dataclass(frozen=True, slots=True)
class OriginFinding:
    """Either a verdict of the rules engine, or the one question that decides it. Both are empty without a product."""

    result: ToolResult | None = None
    question: NextQuestion | None = None
    #: The case with the verdict and with what was looked up on the way, such as the HS codes of materials.
    case: Case | None = None


# --- origin -------------------------------------------------------------------------------------------------------------

#: From the worst to the best.
_VERDICTS: tuple[Verdict, ...] = ("DOES_NOT_QUALIFY", "NEEDS_REVIEW", "QUALIFIES")
_RANK = {verdict: rank for rank, verdict in enumerate(_VERDICTS)}


@dataclass(frozen=True, slots=True)
class _Span:
    """The verdicts that are still possible, from the worst to the best."""

    worst: int
    best: int
    #: The best verdict that answers can still lead to. What the user is unsure about counts with its worst value here.
    reachable: int

    @property
    def is_settled(self) -> bool:
        return self.worst == self.best

    @property
    def is_blocked(self) -> bool:
        """Something the user cannot answer stands in the way, so more questions would only cost time."""
        return self.reachable < self.best

    @property
    def final(self) -> int | None:
        """The verdict if the conversation ends here, or None if there is more to ask."""
        if self.is_settled:
            return self.worst
        return _RANK["NEEDS_REVIEW"] if self.is_blocked else None


@dataclass
class _Engine:
    """Asks the rules engine, and never twice for the same request."""

    services: Services
    _answers: dict[str, asyncio.Task[int]] = field(default_factory=dict)

    async def _rank(self, request: OriginCheckRequest) -> int:
        body = request.model_dump(mode="json", exclude_none=True)
        key = json.dumps(body, sort_keys=True)
        if key not in self._answers:
            self._answers[key] = asyncio.create_task(self._evaluate(body))
        return await self._answers[key]

    async def _evaluate(self, body: dict[str, Any]) -> int:
        answer = await self.services.engine.evaluate(body)
        return _RANK[answer["verdict"]]

    async def span(self, case: Case, chosen: Mapping[Point, View] | None = None) -> _Span:
        rules = fitting_rules(case) or [""]
        chosen = chosen or {}
        unsure: dict[Point, View] = dict.fromkeys(_unsure_points(case), "worst")
        productions = [
            Production(case, "worst", chosen),
            Production(case, "best", chosen),
            Production(case, "best", {**chosen, **unsure}),
        ]
        ranks = await asyncio.gather(*(self._rank(p.request(rule)) for p in productions for rule in rules))
        worst, best, reachable = batched(ranks, len(rules))
        # An unsure user cannot tell which rule fits either, so then the worst one counts.
        return _Span(min(worst), max(best), min(reachable) if "rule" in unsure else max(reachable))


def _unsure_points(case: Case) -> set[Point]:
    """Whoever cannot tell if there are foreign materials cannot tell which ones either."""
    points = {point for point in FIND_OUT if point in case.unsure}
    return points | {"materials"} if "imports" in points else points


def fitting_rules(case: Case) -> list[str]:
    """The rows of the annex that can apply, if it has several for this code. What the user does can already tell."""
    rules = rules_for(case.hs_code)
    if case.rule_id or len(rules) < 2:
        return [case.rule_id] if case.rule_id else []
    conditions = {rule["id"]: rule["condition"].lower() for rule in rules}
    steps = set(case.operations or []) if steps_known(case) else set()
    for word, step in (("embroidered", "EMBROIDERY"), ("obtained by sewing", "MAKING_UP")):
        matching = [rule for rule, condition in conditions.items() if word in condition]
        if matching and step in steps:
            return matching[:1]
        if matching and steps and word == "obtained by sewing":
            return [rule for rule in conditions if rule not in matching]
    return list(conditions)


def _open_points(case: Case) -> list[Point]:
    """What nobody said yet, in the order in which it is easiest to ask."""
    code = case.hs_code
    known, is_raw_product = materials_known(case), is_raw(code)
    named = [m for m in case.materials if not is_vague(m)]
    points: list[Point] = []
    if main_ingredient_open(case):
        points.append("grown")
    if is_raw_product and not named:
        return points
    if is_textile(code) and not steps_known(case):
        points.append("steps")
    # Whoever sews but does not know where the fabric is from cannot answer this either.
    if (
        not known
        and not is_raw_product
        and case.all_indian is None
        and not (is_textile(code) and steps_known(case))
    ):
        points.append("imports")
    asked_steps = steps_known(case) or "steps" in case.unsure
    if any(m.origin == "unknown" for m in named) or (is_textile(code) and not known and asked_steps):
        points.append("material_origin")
    has_shares = case.foreign_share_pct is not None or (
        bool(named) and known and all(m.share_pct is not None for m in named if m.origin == "other")
    )
    is_value_rule = any(test["kind"] in ("MAX_NOM", "MIN_QVC") for test in requirements(code))
    if not has_shares and is_value_rule:
        points.append("share")
    if (not known and case.all_indian is False and not is_textile(code)) or (
        known and any(map(is_vague, case.materials))
    ):
        points.append("materials")
    if any(not m.hs_code for m in named):
        points.append("material_code")
    if not steps_known(case) and "steps" not in points:
        points.append("steps")
    # The tolerance for food counts weight, so a share of the price would not help there.
    is_food = code[:2] in FOOD_CHAPTERS
    if not has_shares and not is_food and "share" not in points and "imports" not in case.unsure:
        points.append("share")
    if len(fitting_rules(case)) > 1:
        points.append("rule")
    return points


def _share_limits(case: Case) -> list[float]:
    """The limits of the rule and of the general tolerance (Article 3.4), highest first."""
    limits = {10.0, 9.0}
    for test in requirements(case.hs_code):
        if test["kind"] in ("MAX_NOM", "MAX_VALUE"):
            limits.add(float(test["pct"]))
        elif test["kind"] == "MIN_QVC":
            limits.add(100 - float(test["pct"]))
    return sorted(limits, reverse=True)


class _Examination:
    def __init__(
        self, services: Services, case: Case, candidates: Mapping[str, Sequence[ProductHit]]
    ) -> None:
        self._engine = _Engine(services)
        self._case = case
        self._candidates = candidates
        self.open_points = _open_points(case)
        self._askable = [point for point in self.open_points if point not in case.unsure]

    async def span(self) -> _Span:
        return await self._engine.span(self._case)

    async def _question(self, point: Point) -> NextQuestion | None:
        case = self._case
        match point:
            case "grown":
                return ask_grown(case)
            case "imports":
                return ask_imports(case, steps_are_open="steps" in self._askable)
            case "steps":
                return ask_steps(case)
            case "materials":
                return ask_materials(case)
            case "material_origin":
                return ask_material_origin(case)
            case "rule":
                return ask_rule(case, fitting_rules(case))
            case "share":
                limits = await self._decisive_shares()
                return ask_share(case, limits) if limits else None
            case "material_code":
                unknown = next(m for m in case.materials if not m.hs_code and not is_vague(m))
                return ask_material_code(case, unknown, self._candidates.get(unknown.name, ()))

    async def _decisive_shares(self) -> list[float]:
        """The highest share that surely leads to a yes, and the highest that can, with good answers to the rest."""
        limits = _share_limits(self._case)
        cases = [merge(self._case, CaseFacts(foreign_share_pct=limit), "tapped") for limit in limits]
        spans = await asyncio.gather(*(self._engine.span(case) for case in cases))
        yes = _RANK["QUALIFIES"]
        surely = [limit for limit, span in zip(limits, spans, strict=True) if span.worst == yes][:1]
        possibly = [limit for limit, span in zip(limits, spans, strict=True) if span.reachable == yes][:1]
        return sorted({*surely, *possibly})

    async def _outcomes(self, point: Point, question: NextQuestion) -> list[_Span]:
        """What each answer leads to. An answer in free words is represented by its extremes."""
        answers = [choice.facts for choice in question.choices if not choice.facts.unsure]
        spans: list[Awaitable[_Span]] = [
            self._engine.span(merge(self._case, facts, "tapped")) for facts in answers
        ]
        if len(answers) < 2:
            spans += [self._engine.span(self._case, {point: view}) for view in ("best", "worst")]
        return list(await asyncio.gather(*spans))

    async def next_question(self) -> NextQuestion | None:
        """The question that settles the verdict with the most of its answers. Easier questions win a tie."""
        best: tuple[int, NextQuestion] | None = None
        questions: dict[Point, NextQuestion] = {}
        for point in self._askable:
            question = await self._question(point)
            if question is None:
                continue
            questions[point] = question
            outcomes = await self._outcomes(point, question)
            settled = sum(outcome.is_settled for outcome in outcomes)
            if settled and _differ(outcomes) and (best is None or settled > best[0]):
                best = settled, question
        if best:
            return best[1]
        if question := await self._first_that_matters(questions):
            return question
        # Several rules cannot be tried as best and worst values, so their question has to stand for itself.
        rule = questions.get("rule")
        return rule if rule and _differ(await self._outcomes("rule", rule)) else None

    async def _first_that_matters(self, questions: Mapping[Point, NextQuestion]) -> NextQuestion | None:
        """No single answer settles it. Then go from the best to the worst case, one open point after the other, and ask
        for the point where the verdict changes. What the user is unsure about stays open all the way: if that alone
        keeps the verdict open, no answer helps and nobody is asked."""
        chosen: dict[Point, View] = dict.fromkeys(questions, "best")
        before = await self._engine.span(self._case, chosen)
        changing, is_settled = None, before.is_settled
        for point in questions:
            chosen[point] = "worst"
            after = await self._engine.span(self._case, chosen)
            is_settled = is_settled or after.is_settled
            if after != before and changing is None:
                outcomes = await self._outcomes(point, questions[point])
                changing = None if _end_alike(outcomes) else questions[point]
            before = after
        return changing if is_settled else None


def _end_alike(outcomes: Sequence[_Span]) -> bool:
    """Every answer ends the conversation with the same verdict."""
    finals = {outcome.final for outcome in outcomes}
    return len(finals) == 1 and None not in finals


def _differ(outcomes: Sequence[_Span]) -> bool:
    """Does it matter which answer the user gives?"""
    return len(set(outcomes)) > 1 and not _end_alike(outcomes)


def _is_the_product_itself(material: Material, case: Case) -> bool:
    """ "Shrimp from Vietnam" for somebody who sells shrimp."""
    names = set(tokenize(f"{case.product} {case.product_name.en}"))
    return is_raw(case.hs_code) and not material.hs_code and not names.isdisjoint(tokenize(material.name))


async def _with_codes(services: Services, case: Case) -> tuple[Case, dict[str, Sequence[ProductHit]]]:
    """Fills in the HS codes of materials. Where no product clearly fits, the closest ones are offered as answers."""
    materials: list[Material] = []
    candidates: dict[str, Sequence[ProductHit]] = {}
    for material in case.materials:
        if _is_the_product_itself(material, case):
            material = material.model_copy(update={"hs_code": case.hs_code[:6]})
        elif not material.hs_code and not is_vague(material):
            found = await find_code(services.products, material.name, case.hs_code)
            material = material.model_copy(update={"hs_code": found.code})
            candidates[material.name] = found.candidates
        materials.append(material)
    return case.model_copy(update={"materials": materials}), candidates


async def examine_origin(services: Services, toolbox: Toolbox, case: Case) -> OriginFinding:
    """Checks origin as far as the known facts allow, and asks for the fact that decides the rest."""
    if len(case.hs_code) < 6:
        return OriginFinding(case=case)
    case, candidates = await _with_codes(services, case)
    if len(rules := fitting_rules(case)) == 1 and not case.rule_id:
        known_from = case.known_from | {"rule_id": "found"}
        case = case.model_copy(update={"rule_id": rules[0], "known_from": known_from})
    examination = _Examination(services, case, candidates)
    span = await examination.span()
    if not (span.is_settled or span.is_blocked) and (question := await examination.next_question()):
        return OriginFinding(question=question, case=case)

    verdict: Verdict = _VERDICTS[span.worst] if span.is_settled else "NEEDS_REVIEW"
    case = case.model_copy(update={"verdict": verdict, "criterion": ""})
    request = production(case)
    assert request is not None  # noqa: S101 - there is a code
    result = await toolbox.check_origin(request)
    if verdict == "QUALIFIES":
        case = case.model_copy(update={"criterion": result.data["criterion"] or "PSR"})
    return OriginFinding(result=_explained(result, case, examination.open_points), case=case)


# --- the result in words ------------------------------------------------------------------------------------------------

_SUMMARY: dict[str, Text] = {
    "QUALIFIES": Text(
        en="{product}: this counts as Indian under the agreement.",
        hi="{product}: समझौते के तहत यह योग्य है और भारतीय माना जाएगा।",
        ta="{product}: ஒப்பந்தத்தின் கீழ் இது தகுதி பெறுகிறது, இந்தியப் பொருளாகக் கருதப்படும்.",
    ),
    "NEEDS_REVIEW": Text(
        en="{product}: we cannot say yes or no yet. Some points are still open.",
        hi="{product}: अभी हाँ या नहीं कहना संभव नहीं है। कुछ बातों की और जाँच ज़रूरी है।",
        ta="{product}: இப்போது ஆம் அல்லது இல்லை என்று சொல்ல முடியாது. சில விஷயங்களுக்கு மேலும் சோதனை தேவை.",
    ),
    "DOES_NOT_QUALIFY": Text(
        en="{product}: as described, this does not count as Indian under the agreement yet.",
        hi="{product}: जैसा बताया गया है, समझौते के तहत यह अभी योग्य नहीं है।",
        ta="{product}: நீங்கள் சொன்னபடி, ஒப்பந்தத்தின் கீழ் இதற்கு இப்போது தகுதி இல்லை.",
    ),
}


def _fact(label: Text, value: Text) -> Fact:
    return Fact(
        label=label.en,
        label_hi=label.hi,
        label_ta=label.ta,
        value=value.en,
        value_hi=value.hi,
        value_ta=value.ta,
    )


def _material_line(material: Material) -> Text:
    code = f" (HS {material.hs_code})" if material.hs_code else ""
    place = country_name({"india": "IN"}.get(material.origin, material.country))
    if not place.en:
        place = {
            "eu": Text(en="EU"),
            "other": Text(en="outside India and the EU", hi="भारत और EU के बाहर", ta="இந்தியா, EU-க்கு வெளியே"),
        }.get(material.origin, Text(en="origin not known", hi="मूल पता नहीं", ta="தோற்றம் தெரியவில்லை"))
    return Text(en=f"{material.name}{code}: {{place}}").fill(place=place)


def _checked_with(case: Case) -> list[Fact]:
    """The codes we looked up and the values we took for granted, so that the user can object."""
    facts = []
    label = Text(en="Material", hi="सामग्री", ta="மூலப்பொருள்")
    facts += [_fact(label, _material_line(m)) for m in case.materials if m.name != UNNAMED_MATERIAL]
    if (
        is_textile(case.hs_code)
        and case.all_indian is not True
        and steps_known(case)
        and not materials_known(case)
    ):
        name = start_material(case)[0]
        facts.append(
            _fact(
                Text(en="Holds for", hi="यह किसके लिए सही है", ta="இது எதற்குப் பொருந்தும்"),
                Text(
                    en=f"{name} from any country. Foreign collars, linings or other fabric parts need another check.",
                    hi="किसी भी देश का धागा या रेशा। विदेशी कॉलर, अस्तर या कपड़े के दूसरे हिस्सों की अलग जाँच चाहिए।",
                    ta="எந்த நாட்டின் நூலுக்கும் இழைக்கும். வெளிநாட்டுக் காலர், லைனிங் போன்ற துணிப் பாகங்களுக்கு வேறு சோதனை தேவை.",
                ),
            )
        )
    return facts


def _tolerance_hint(case: Case) -> list[Fact]:
    """We do not ask about it, because the main material hardly ever is that cheap. But it would change the verdict."""
    if case.foreign_share_pct is not None or is_raw(case.hs_code):
        return []
    limit = 9 if case.hs_code[:2] in {"61", "62", "63"} else 10
    return [
        _fact(
            Text(en="Exception", hi="अपवाद", ta="விதிவிலக்கு"),
            Text(
                en=f"Tell me if all foreign materials together cost at most {limit} % of your price. Then it can still qualify.",
                hi=f"अगर सारी विदेशी सामग्री कीमत के {limit} % से ज़्यादा नहीं है, तो बताइए। तब यह योग्य हो सकता है।",
                ta=f"வெளிநாட்டு மூலப்பொருட்கள் மொத்தமாக விலையில் {limit} %-ஐத் தாண்டாவிட்டால் சொல்லுங்கள். அப்போது தகுதி கிடைக்கலாம்.",
            ),
        )
    ]


def _without_assumed_amounts(result: ToolResult) -> tuple[list[Fact], dict[str, Any]]:
    """The engine calculated with extreme shares of a price of 100. Nobody said these numbers, so nobody may read them."""
    steps = result.data["next_steps"]
    hidden = {step["text"] for step in steps if step["amount"] is not None}
    figures = dict.fromkeys(result.data["figures"])
    facts = [f for f in result.facts if f.label != "Foreign materials" and f.value not in hidden]
    kept = [step for step in steps if step["amount"] is None]
    return facts, result.data | {"next_steps": kept, "figures": figures}


def _share_fact(case: Case) -> list[Fact]:
    share = case.foreign_share_pct
    if share is None or share == 100:  # 100 stands for "more than the limit"
        return []
    return [
        _fact(
            Text(en="Foreign materials", hi="विदेशी सामग्री", ta="வெளிநாட்டு மூலப்பொருட்கள்"),
            Text(
                en=f"at most {share:g} % of the price",
                hi=f"कीमत का ज़्यादा से ज़्यादा {share:g} %",
                ta=f"விலையில் அதிகபட்சம் {share:g} %",
            ),
        )
    ]


def _explained(result: ToolResult, case: Case, open_points: Sequence[Point]) -> ToolResult:
    """Adds what the check was based on. If we could not settle the verdict, the engine's own wording has to go."""
    summary = _SUMMARY[case.verdict].fill(product=product_words(case))
    facts, data = _without_assumed_amounts(result)
    if data["verdict"] != case.verdict:
        data |= {"verdict": case.verdict, "criterion": None, "headline": summary.en}
        facts = []
    facts += [*_share_fact(case), *_checked_with(case)]
    if case.verdict == "NEEDS_REVIEW":
        label = Text(en="Find out", hi="यह पता करें", ta="இதைக் கண்டறியுங்கள்")
        relevant = [point for point in open_points if point in case.unsure] or open_points[:2]
        facts += [_fact(label, FIND_OUT[point]) for point in relevant]
    elif case.verdict == "DOES_NOT_QUALIFY":
        facts += _tolerance_hint(case)
    return result.model_copy(
        update={
            "facts": facts,
            "data": data,
            "summary": summary.en,
            "summary_hi": summary.hi,
            "summary_ta": summary.ta,
        }
    )


# --- first estimates ----------------------------------------------------------------------------------------------------

_USUAL_COUNTRY, _USUAL_VALUE = "DE", 10_000.0


async def with_assumptions(services: Services, case: Case) -> Case:
    """Fills in what a first estimate needs (country, value, weight) and marks it as assumed."""
    assumed = merge(case, CaseFacts(destination=_USUAL_COUNTRY, value_eur=_USUAL_VALUE), "assumed")
    if assumed.net_weight_kg is not None or not assumed.hs_code or assumed.value_eur is None:
        return assumed
    async with services.database.session() as session:
        price = await session.scalar(
            select(Opportunity.india_eur_per_kg).where(Opportunity.hs6 == assumed.hs_code[:6])
        )
    if not price:
        return assumed
    weight = max(round(assumed.value_eur / price), 1)
    return merge(assumed, CaseFacts(net_weight_kg=weight), "assumed")


# --- other questions ----------------------------------------------------------------------------------------------------


def ask_product(hits: Sequence[ProductHit] = ()) -> NextQuestion:
    """Without ``hits``: what do you sell? With several close ``hits``: which one is it?"""
    if not hits:
        return NextQuestion(
            id="product",
            text=Text(
                en="What do you sell? A few words are enough, for example “cotton T-shirts”.",
                hi="आप क्या बेचते हैं? कुछ शब्द काफ़ी हैं, जैसे “सूती टी-शर्ट”।",
                ta="நீங்கள் என்ன விற்கிறீர்கள்? சில சொற்கள் போதும். உதாரணம்: “காட்டன் டி-ஷர்ட்”.",
            ),
        )
    return NextQuestion(
        id="product",
        text=Text(
            en="Which of these is your product?",
            hi="इनमें से आपका उत्पाद कौन सा है?",
            ta="இவற்றில் உங்கள் பொருள் எது?",
        ),
        why=Text(
            en="Each of them has its own duty and its own rules.",
            hi="हर उत्पाद का शुल्क और नियम अलग है।",
            ta="ஒவ்வொன்றுக்கும் வரியும் விதிகளும் வேறு.",
        ),
        choices=[
            Choice(
                label=Text(en=hit.product.name, hi=hit.product.name_hi),
                facts=CaseFacts(product=hit.product.name, hs_code=hit.product.hs6),
            )
            for hit in hits[:4]
        ],
    )


_OR_SHOW_IT = Text(
    en="You can also show me the invoice: take a photo or attach the file.",
    hi="आप इनवॉइस दिखा भी सकते हैं: फ़ोटो लें या फ़ाइल जोड़ें।",
    ta="இன்வாய்ஸையும் காட்டலாம்: புகைப்படம் எடுங்கள் அல்லது கோப்பை இணையுங்கள்.",
)


def ask_statement_details(case: Case) -> NextQuestion | None:
    """The next detail that a Statement on Origin still needs, or None if it is complete."""
    if not case.invoice_number:
        text = Text(
            en="What is the number of your invoice?",
            hi="आपके इनवॉइस का नंबर क्या है?",
            ta="உங்கள் இன்வாய்ஸ் எண் என்ன?",
        )
        return NextQuestion(id="invoice_number", text=text, why=_OR_SHOW_IT)
    if case.invoice_date is None:
        text = Text(
            en="What is the date of the invoice?", hi="इनवॉइस की तारीख क्या है?", ta="இன்வாய்ஸின் தேதி என்ன?"
        )
        today = Choice(label=Text(en="Today", hi="आज", ta="இன்று"), facts=CaseFacts(invoice_date=date.today()))
        return NextQuestion(id="invoice_date", text=text, why=_OR_SHOW_IT, choices=[today])
    if not case.place:
        text = Text(
            en="In which city do you sign the statement?",
            hi="आप घोषणा पर किस शहर में हस्ताक्षर करेंगे?",
            ta="எந்த ஊரில் அறிவிப்பில் கையெழுத்திடுவீர்கள்?",
        )
        return NextQuestion(id="place", text=text, why=_OR_SHOW_IT)
    if not case.business_name:
        text = Text(
            en="What is the name of your business, as it is on the invoice?",
            hi="इनवॉइस पर आपके व्यवसाय का नाम क्या है?",
            ta="இன்வாய்ஸில் உள்ளபடி உங்கள் நிறுவனத்தின் பெயர் என்ன?",
        )
        return NextQuestion(id="business_name", text=text, why=_OR_SHOW_IT)
    return None


#: What people ask next, and the note that answers it.
_ABOUT_SERVICES = {
    "staff-in-the-eu#1": Text(
        en="Can I send my staff to a client in the EU?",
        hi="क्या मैं अपने कर्मचारी EU में ग्राहक के यहाँ भेज सकता हूँ?",
        ta="என் ஊழியர்களை EU வாடிக்கையாளரிடம் அனுப்பலாமா?",
    ),
    "services-tax-and-data#1": Text(
        en="Do I charge EU VAT on my invoice?",
        hi="क्या मुझे इनवॉइस पर EU का VAT लगाना है?",
        ta="என் இன்வாய்ஸில் EU VAT சேர்க்க வேண்டுமா?",
    ),
    "services-tax-and-data#2": Text(
        en="What about the personal data of my clients?",
        hi="मेरे ग्राहकों के निजी डेटा के लिए क्या नियम हैं?",
        ta="வாடிக்கையாளர்களின் தனிப்பட்ட தரவுக்கு என்ன விதிகள்?",
    ),
}


def suggestions(case: Case, done: Sequence[Topic], known: frozenset[str] = frozenset()) -> list[Suggestion]:
    """At most three useful next steps that were not done yet. ``known`` has the questions and notes so far."""
    if case.service:
        return [
            Suggestion(label=label, topic="services")
            for note, label in _ABOUT_SERVICES.items()
            if known.isdisjoint({note, label.en, label.hi, label.ta})
        ]
    if not case.hs_code:
        return []
    offers: list[Suggestion] = []
    if case.verdict == "QUALIFIES":
        label = Text(
            en="Prepare the Statement on Origin", hi="मूल घोषणा तैयार करें", ta="தோற்ற அறிவிப்பைத் தயார் செய்யுங்கள்"
        )
        offers.append(Suggestion(label=label, topic="statement"))
    elif not case.verdict:
        label = Text(en="Does my product qualify?", hi="क्या मेरा उत्पाद योग्य है?", ta="என் பொருள் தகுதி பெறுமா?")
        offers.append(Suggestion(label=label, topic="origin"))
    offers += [
        Suggestion(
            label=Text(
                en="What does my buyer pay in total?",
                hi="मेरे खरीदार को कुल कितना देना होगा?",
                ta="என் வாங்குபவர் மொத்தம் எவ்வளவு செலுத்துவார்?",
            ),
            topic="cost",
        ),
        Suggestion(
            label=Text(en="Which EU rules apply?", hi="EU के कौन से नियम लागू हैं?", ta="எந்த EU விதிகள் பொருந்தும்?"),
            topic="requirements",
        ),
        Suggestion(
            label=Text(en="Make an export plan", hi="निर्यात योजना बनाएँ", ta="ஏற்றுமதித் திட்டம் உருவாக்குங்கள்"),
            topic="plan",
            link=f"/my/plans?code={case.hs_code}&to={case.destination or _USUAL_COUNTRY}",
        ),
    ]
    return [offer for offer in offers if offer.topic not in done][:3]
