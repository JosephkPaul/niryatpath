"""The tools of the assistant.

They are plain async functions with typed parameters. LangChain, the MCP server and the CrewAI crew all build
their own tool definitions from these signatures and docstrings, so a tool is described exactly once.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from datetime import date
from typing import Annotated

from pydantic import Field
from tradecore.reference import load_partners

from niryat_api.assistant.schemas import Fact, ToolResult
from niryat_api.assistant.summaries import (
    cost_summary,
    duty_summary,
    euro,
    group_summary,
    has_rival,
    large_amount,
    market_summary,
    month,
    not_included,
    opportunities_summary,
    pretty_code,
    requirements_summary,
)
from niryat_api.database.models import TariffLine
from niryat_api.domain import landed_cost, markets, origin, requirements, tariffs
from niryat_api.errors import NotFound, Unprocessable
from niryat_api.language import Text
from niryat_api.services import Services

Code = Annotated[str, Field(description="HS code with 6 or 8 digits, for example 610910")]
EXAMPLE_VALUE = 10_000


def percent(value: float | None) -> str:
    return "unknown" if value is None else f"{value:g} %"


def _summary(text: Text) -> dict[str, str]:
    return {"summary": text.en, "summary_hi": text.hi, "summary_ta": text.ta}


_ORIGIN_RULE = Text(
    en="Each option on its own is enough. Foreign materials are allowed as far as the option says.",
    hi="कोई भी एक विकल्प काफ़ी है। विदेशी सामग्री उतनी ही चलेगी जितनी विकल्प में लिखी है।",
    ta="ஒரே ஒரு வழி போதும். அந்த வழி அனுமதிக்கும் அளவுக்கு வெளிநாட்டு மூலப்பொருட்களைப் பயன்படுத்தலாம்.",
)


class Toolbox:
    def __init__(self, services: Services) -> None:
        self._services = services

    @property
    def _start(self) -> date:
        return self._services.settings.entry_into_force

    async def find_product(
        self, query: Annotated[str, Field(description="Product name in English or Hindi, or an HS code")]
    ) -> ToolResult:
        """Find the HS code of a product. Use this first when you only know the name of the product."""
        hits = await self._services.products.search(query, 5)
        return ToolResult(
            tool="find_product",
            title=f"Products that match '{query}'",
            facts=[Fact(label=f"HS {hit.product.hs6}", value=hit.product.name) for hit in hits],
            data={
                "matches": [
                    {"code": h.product.hs6, "name": h.product.name, "sector": h.product.sector} for h in hits
                ]
            },
        )

    async def duty_savings(
        self,
        code: Code,
        value_eur: Annotated[
            float | None, Field(description="Customs value of the shipment in euro", gt=0)
        ] = None,
        net_weight_kg: Annotated[
            float | None, Field(description="Net weight of the shipment in kg", gt=0)
        ] = None,
    ) -> ToolResult:
        """EU customs duty for a product from India: today, and in each year of the India-EU agreement."""
        value = value_eur or EXAMPLE_VALUE
        async with self._services.database.session() as session:
            product, lines = await tariffs.product_group(session, code)
            name = Text(en=product.name, hi=product.name_hi)
            facts = [
                Fact(
                    label="Product",
                    label_hi="उत्पाद",
                    value=f"{product.name} (HS {pretty_code(code)})",
                    value_hi=f"{product.name_hi or product.name} (HS {pretty_code(code)})",
                )
            ]
            try:
                report = await tariffs.calculate_savings(
                    session,
                    tariffs.SavingsRequest.model_validate(
                        {"code": code, "value_eur": value, "net_weight_kg": net_weight_kg}
                    ),
                    self._start,
                )
            except Unprocessable as error:
                facts += _group_facts(lines)
                facts.append(Fact(label="Note", label_hi="ध्यान दें", value=error.detail))
                return ToolResult(
                    tool="duty_savings",
                    title="EU duty today and under the agreement",
                    **_summary(group_summary(lines, name, self._start)),
                    facts=facts,
                    link=f"/products/{product.hs6}",
                    data=error.extra,
                )
        facts += _duty_facts(report, is_example=value_eur is None)
        return ToolResult(
            tool="duty_savings",
            title="EU duty today and under the agreement",
            **_summary(duty_summary(report, name)),
            facts=facts,
            link=f"/products/{product.hs6}",
            data=report.model_dump(mode="json"),
        )

    async def origin_rule(self, code: Code) -> ToolResult:
        """What a product must fulfil to count as Indian under the agreement (rules of origin)."""
        rules = await origin.origin_rules(self._services.engine, code)
        facts = []
        for rule in rules.rules:
            scope = f" ({rule.condition})" if rule.condition else ""
            for number, option in enumerate(rule.options, start=1):
                name = f"Option {number}{scope}" if len(rule.options) > 1 else f"Rule{scope}"
                facts.append(Fact(label=name, label_hi=f"विकल्प {number}{scope}", value=option))
            facts.append(Fact(label="Source", label_hi="स्रोत", value=f"FTA Annex 3-B, page {rule.page}"))
        if rules.quota_tonnes:
            facts.append(
                Fact(
                    label="Easier rule inside a yearly quota",
                    label_hi="कोटा के भीतर आसान नियम",
                    value=f"{rules.quota_tonnes:,} tonnes per year",
                    value_hi=f"प्रति वर्ष {rules.quota_tonnes:,} टन",
                )
            )
        return ToolResult(
            tool="origin_rule",
            title="Origin rule",
            **_summary(_ORIGIN_RULE),
            facts=facts,
            link=f"/origin?code={code[:6]}",
            data=rules.model_dump(mode="json", exclude={"simple_operations"}),
        )

    async def check_origin(self, production: origin.OriginCheckRequest) -> ToolResult:
        """Check a bill of materials against the origin rule. Needs every material with its HS code and value."""
        result = await origin.check_origin(self._services.engine, production)
        facts = [Fact(label="Result", label_hi="परिणाम", value=result.headline)]
        if (share := result.figures.foreign_share_of_ex_works) is not None:
            facts.append(
                Fact(
                    label="Foreign materials",
                    label_hi="विदेशी सामग्री",
                    value=f"{percent(share)} of the price",
                    value_hi=f"कीमत का {percent(share)}",
                )
            )
        facts += [
            Fact(label="Next step", label_hi="अगला कदम", value=step.text) for step in result.next_steps[:4]
        ]
        return ToolResult(
            tool="check_origin",
            title="Origin check",
            facts=facts,
            link="/origin",
            data=result.model_dump(mode="json"),
        )

    async def eu_requirements(self, code: Code) -> ToolResult:
        """EU rules for a product besides customs duty: safety, chemicals, labels, forests, carbon and paperwork."""
        rules = requirements.checklist(code, date.today())
        facts = []
        for rule in rules[:8]:
            when = (
                f" Applies from {rule.applies_from:%d %B %Y}."
                if rule.is_upcoming and rule.applies_from
                else ""
            )
            facts.append(Fact(label=rule.title, value=f"{rule.summary}{when}"))
        return ToolResult(
            tool="eu_requirements",
            title="EU rules for this product",
            **_summary(requirements_summary([rule.title for rule in rules])),
            facts=facts,
            link=f"/products/{code[:6]}#rules",
            data={"requirements": [rule.model_dump(mode="json") for rule in rules]},
        )

    async def market_position(self, code: Code) -> ToolResult:
        """EU imports of a product, India's share, the biggest seller of five other countries, and the duty saving."""
        async with self._services.database.session() as session:
            product, _ = await tariffs.product_group(session, code)
            row = await tariffs.opportunity(session, code)
        if row is None:
            raise NotFound("We have no EU import statistics for this product.")
        info = markets.to_info(row, product)
        facts = [
            Fact(
                label="EU imports from outside the EU",
                label_hi="EU का आयात",
                value=f"{large_amount(info.eu_import_eur).en} in {info.trade_year}",
                value_hi=f"{info.trade_year} में {large_amount(info.eu_import_eur).hi}",
            ),
            Fact(
                label="Imports from India",
                label_hi="भारत से आयात",
                value=f"{large_amount(info.india_eur).en}, {info.india_share:.1%} of the total",
                value_hi=f"{large_amount(info.india_eur).hi}, कुल का {info.india_share:.1%}",
            ),
        ]
        if info.top_rival and has_rival(info):
            rivals = load_partners()
            compared = ", ".join(name for code, (name, _) in rivals.items() if code != "IN")
            compared_hi = ", ".join(name for code, (_, name) in rivals.items() if code != "IN")
            # Plans look for the start of this label, see ``plans/checks.py``.
            facts.append(
                Fact(
                    label="Strongest rival among the five countries we compare",
                    label_hi="जिन पाँच देशों से तुलना की, उनमें सबसे आगे",
                    value=f"{rivals[info.top_rival][0]} with {info.rival_share:.1%}"
                    f" (compared: {compared}. Other countries can sell more)",
                    value_hi=f"{rivals[info.top_rival][1]}: {info.rival_share:.1%}"
                    f" (तुलना: {compared_hi}। दूसरे देश इससे ज़्यादा बेच सकते हैं)",
                )
            )
        if info.india_growth is not None:
            facts.append(
                Fact(
                    label="Growth of imports from India",
                    label_hi="भारत से आयात की वृद्धि",
                    value=f"{info.india_growth:+.1%} in one year",
                    value_hi=f"एक साल में {info.india_growth:+.1%}",
                )
            )
        facts += [
            Fact(
                label="Duty that buyers would save in the first year, on what India sells there today",
                label_hi="भारत की आज की बिक्री पर पहले वर्ष की शुल्क बचत",
                value=large_amount(info.yearly_saving_eur).en,
                value_hi=large_amount(info.yearly_saving_eur).hi,
            ),
            Fact(
                label="Place in our ranking of chances",
                label_hi="अवसरों की हमारी सूची में स्थान",
                value=f"{info.rank} of all products",
                value_hi=f"सभी उत्पादों में {info.rank}",
            ),
        ]
        if product.hs6.startswith("29"):
            note = tariffs.MEDICINE_NOTE
            facts.append(Fact(label="Note", label_hi="ध्यान दें", value=note.en, value_hi=note.hi))
        return ToolResult(
            tool="market_position",
            title=f"EU market for {product.name}",
            **_summary(market_summary(info)),
            facts=facts,
            link=f"/products/{product.hs6}#market",
            data=info.model_dump(mode="json"),
        )

    async def best_opportunities(
        self,
        sector: Annotated[
            str, Field(description="Sector name such as 'Textiles and clothing', or empty for all")
        ] = "",
        limit: Annotated[int, Field(ge=1, le=15)] = 5,
    ) -> ToolResult:
        """Products with the best chances for Indian exporters under the agreement, best first."""
        async with self._services.database.session() as session:
            page = await markets.ranked(session, sector=sector or None, only_with_saving=True, limit=limit)
        return ToolResult(
            tool="best_opportunities",
            title=f"Best opportunities{f' in {sector}' if sector else ''}",
            **_summary(opportunities_summary(page.items)),
            facts=[
                Fact(
                    label=f"{item.name} (HS {pretty_code(item.hs6)})",
                    label_hi=f"{item.name_hi or item.name} (HS {pretty_code(item.hs6)})",
                    value=(
                        f"duty {percent(item.today_pct)} today, {percent(item.agreement_pct)} in year 1,"
                        f" {percent(item.agreement_year5_pct)} in year 5;"
                        f" EU imports {large_amount(item.eu_import_eur).en}; buyers would save {large_amount(item.yearly_saving_eur).en}"
                        " in the first year, on what India sells there today"
                    ),
                    value_hi=(
                        f"शुल्क आज {percent(item.today_pct)}, वर्ष 1 में {percent(item.agreement_pct)},"
                        f" वर्ष 5 में {percent(item.agreement_year5_pct)}; EU का आयात {large_amount(item.eu_import_eur).hi};"
                        f" खरीदारों की सालाना बचत {large_amount(item.yearly_saving_eur).hi}"
                    ),
                )
                for item in page.items
            ],
            link="/opportunities",
            data=page.model_dump(mode="json"),
        )

    async def landed_cost(self, shipment: landed_cost.LandedCostRequest) -> ToolResult:
        """What an EU buyer pays at the door for a shipment, today and under the agreement."""
        async with self._services.database.session() as session:
            result = await landed_cost.compare(session, self._services.engine, shipment, self._start)
        missing = not_included(shipment)
        return ToolResult(
            tool="landed_cost",
            title=f"Landed cost in {result.country.name}",
            **_summary(cost_summary(result, shipment)),
            facts=[
                Fact(
                    label="Today",
                    label_hi="आज",
                    value=f"{euro(result.today.landed_cost)} (duty {euro(result.today.duty)})",
                    value_hi=f"{euro(result.today.landed_cost)} (शुल्क {euro(result.today.duty)})",
                ),
                Fact(
                    label="Under the agreement",
                    label_hi="समझौते के तहत",
                    value=f"{euro(result.under_agreement.landed_cost)} (duty {euro(result.under_agreement.duty)})",
                    value_hi=f"{euro(result.under_agreement.landed_cost)} (शुल्क {euro(result.under_agreement.duty)})",
                ),
                Fact(label="The buyer saves", label_hi="खरीदार की बचत", value=euro(result.buyer_saves)),
                Fact(
                    label="Room to raise your price",
                    label_hi="कीमत बढ़ाने की गुंजाइश",
                    value=percent(result.price_room_percent),
                ),
                Fact(label="Not included", label_hi="शामिल नहीं", value=missing.en, value_hi=missing.hi),
            ],
            link="/landed-cost",
            data=result.model_dump(mode="json"),
        )

    async def search_notes(
        self,
        query: Annotated[str, Field(description="Question or keywords in English")],
        code: Annotated[str, Field(description="HS code, if the question is about one product")] = "",
    ) -> ToolResult:
        """Search our notes and the official texts: dates, proof of origin, customs steps, EU rules, India's side."""
        found = await self._services.knowledge.find([query], code=code, limit=5, laws=2)
        hits, laws = found.notes, [law for law in found.laws if law.is_a_match]
        return ToolResult(
            tool="search_notes",
            title=f"Notes about '{query}'",
            facts=[
                Fact(label=f"{hit.passage.title}: {hit.passage.heading}", value=hit.passage.text)
                for hit in hits
            ]
            + [
                Fact(
                    label=f"Official text, {law.document.short_title}, {law.passage.place}: {law.passage.heading}",
                    value=law.excerpt,
                )
                for law in laws
            ],
            data={
                "sources": [{"id": hit.passage.id, "links": hit.passage.sources} for hit in hits]
                + [
                    {"id": law.passage.id, "links": [{"label": law.document.note, "url": law.url}]}
                    for law in laws
                ]
            },
        )

    def functions(self) -> list[Callable[..., Awaitable[ToolResult]]]:
        """Read-only tools that any agent may call."""
        return [
            self.find_product,
            self.duty_savings,
            self.origin_rule,
            self.check_origin,
            self.eu_requirements,
            self.market_position,
            self.best_opportunities,
            self.landed_cost,
            self.search_notes,
        ]


def _group_facts(lines: Sequence[TariffLine]) -> list[Fact]:
    facts = []
    for codes, duty, staging in tariffs.group_by_duty(lines)[:6]:
        names = ", ".join(pretty_code(code) for code in codes[:4])
        more = f" and {len(codes) - 4} more" if len(codes) > 4 else ""
        more_hi = f" और {len(codes) - 4} अन्य" if len(codes) > 4 else ""
        facts.append(
            Fact(
                label=f"HS {names}{more}",
                label_hi=f"HS {names}{more_hi}",
                value=f"{duty} today. {staging.label}",
                value_hi=f"आज {duty}. {staging.label_hi}",
            )
        )
    return facts


def _today_fact(report: tariffs.SavingsResponse) -> Fact:
    normal, value_hi = report.normal_duty_text, ""
    match report.gsp_status:
        case "suspended":
            value = f"GSP is suspended for this group from India until the end of 2028, so {normal} applies"
            value_hi = f"भारत के इस समूह के लिए GSP 2028 के अंत तक निलंबित है, इसलिए {normal} लागू है"
        case "not_covered":
            value = f"not covered by GSP, so {normal} applies"
            value_hi = f"GSP में शामिल नहीं, इसलिए {normal} लागू है"
        case _:
            value = report.gsp_duty_text
    return Fact(label="Duty today with GSP", label_hi="आज GSP के साथ शुल्क", value=value, value_hi=value_hi)


def _duty_facts(report: tariffs.SavingsResponse, *, is_example: bool) -> list[Fact]:
    amount = euro(report.value_eur)
    shipment = f"an example shipment of {amount}" if is_example else amount
    shipment_hi = f"{amount} के {'उदाहरण ' if is_example else ''}माल पर"
    facts = [
        Fact(label="Normal EU duty", label_hi="सामान्य EU शुल्क", value=report.normal_duty_text),
        _today_fact(report),
        Fact(
            label="Under the agreement",
            label_hi="समझौते के तहत",
            value=report.staging.label,
            value_hi=report.staging.label_hi,
        ),
    ]
    rates = [year.duty_text for year in report.years]
    if len(set(rates)) > 1:
        steps = [
            f"year {y.year}: {y.duty_text}"
            for y, before in zip(report.years, [None, *rates], strict=False)
            if y.duty_text != before
        ]
        value = ", ".join(steps)
        value_hi = value.replace("year", "वर्ष").replace("Free", "शून्य")
        facts.append(Fact(label="Duty by year", label_hi="वर्ष के अनुसार शुल्क", value=value, value_hi=value_hi))
    facts += [
        Fact(
            label="Duty today",
            label_hi="आज का शुल्क",
            value=f"{euro(report.today_eur)} on {shipment}",
            value_hi=f"{shipment_hi} {euro(report.today_eur)}",
        ),
        Fact(
            label="Saving in the first year",
            label_hi="पहले वर्ष की बचत",
            value=f"{euro(report.first_year_saving_eur)} on {shipment}",
            value_hi=f"{shipment_hi} {euro(report.first_year_saving_eur)}",
        ),
        Fact(
            label="Expected start of the agreement",
            label_hi="समझौते की अपेक्षित शुरुआत",
            value=f"{report.entry_into_force:%d %B %Y} (forecast, not a legal date)",
            value_hi=f"{report.entry_into_force.day} {month(report.entry_into_force).hi} (अनुमान, कानूनी तारीख नहीं)",
        ),
    ]
    facts += [Fact(label="Note", label_hi="ध्यान दें", value=note.en, value_hi=note.hi) for note in report.notes]
    return facts
