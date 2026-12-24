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
from niryat_api.database.models import TariffLine
from niryat_api.domain import landed_cost, markets, origin, requirements, tariffs
from niryat_api.errors import NotFound, Unprocessable
from niryat_api.services import Services

Code = Annotated[str, Field(description="HS code with 6 or 8 digits, for example 610910")]
EXAMPLE_VALUE = 10_000


def euro(amount: float) -> str:
    return f"EUR {amount:,.0f}" if amount >= 100 or amount == int(amount) else f"EUR {amount:,.2f}"


def percent(value: float | None) -> str:
    return "unknown" if value is None else f"{value:g} %"


def pretty_code(code: str) -> str:
    """6109 10 00, the way tariffs print it."""
    return " ".join(part for part in (code[:4], code[4:6], code[6:8], code[8:]) if part)


def _big(amount: float) -> str:
    if amount >= 1e9:
        return f"EUR {amount / 1e9:.1f} billion"
    return (
        f"EUR {amount / 1e6:.1f} million"
        if amount >= 1e6
        else euro(round(amount, -3) if amount >= 1e4 else amount)
    )


def _big_hi(amount: float) -> str:
    """Large amounts in crore (10 million) and lakh (100 thousand), the units Indian readers use."""
    if amount >= 1e7:
        crore = amount / 1e7
        return f"EUR {crore:,.0f} करोड़" if crore >= 100 else f"EUR {crore:.1f} करोड़"
    return f"EUR {amount / 1e5:.1f} लाख" if amount >= 1e5 else _big(amount)


_MONTHS_HI = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()


def _month_hi(day: date) -> str:
    return f"{_MONTHS_HI[day.month - 1]} {day.year}"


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
                summary, summary_hi = _group_summary(
                    lines, product.name, product.name_hi or product.name, self._start
                )
                return ToolResult(
                    tool="duty_savings",
                    title="EU duty today and under the agreement",
                    summary=summary,
                    summary_hi=summary_hi,
                    facts=facts,
                    link=f"/products/{product.hs6}",
                )
        facts += _duty_facts(report, is_example=value_eur is None)
        summary, summary_hi = _duty_summary(report, product.name, product.name_hi or product.name)
        return ToolResult(
            tool="duty_savings",
            title="EU duty today and under the agreement",
            summary=summary,
            summary_hi=summary_hi,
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
            summary="Each option on its own is enough. Foreign materials are allowed as far as the option says.",
            summary_hi="कोई भी एक विकल्प काफ़ी है। विदेशी सामग्री उतनी ही चलेगी जितनी विकल्प में लिखी है।",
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
            facts=facts,
            link=f"/products/{code[:6]}#rules",
            data={"requirements": [rule.model_dump(mode="json") for rule in rules]},
        )

    async def market_position(self, code: Code) -> ToolResult:
        """EU imports of a product, India's share, the strongest rival country and the yearly duty saving."""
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
                value=f"{_big(info.eu_import_eur)} in {info.trade_year}",
                value_hi=f"{info.trade_year} में {_big_hi(info.eu_import_eur)}",
            ),
            Fact(
                label="Imports from India",
                label_hi="भारत से आयात",
                value=f"{_big(info.india_eur)}, {info.india_share:.1%} of the total",
                value_hi=f"{_big_hi(info.india_eur)}, कुल का {info.india_share:.1%}",
            ),
        ]
        if info.top_rival and info.rival_share is not None:
            rivals = load_partners()
            compared = ", ".join(name for code, (name, _) in rivals.items() if code != "IN")
            facts.append(
                Fact(
                    label=f"Strongest rival among {compared}",
                    label_hi="सबसे बड़ा प्रतिस्पर्धी",
                    value=f"{rivals[info.top_rival][0]} with {info.rival_share:.1%}",
                    value_hi=f"{rivals[info.top_rival][0]}: {info.rival_share:.1%}",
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
                label="Duty that buyers would save per year",
                label_hi="प्रति वर्ष शुल्क बचत",
                value=_big(info.yearly_saving_eur),
                value_hi=_big_hi(info.yearly_saving_eur),
            ),
            Fact(
                label="Opportunity rank",
                label_hi="अवसर क्रम",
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
            facts=[
                Fact(
                    label=f"{item.name} (HS {pretty_code(item.hs6)})",
                    label_hi=f"{item.name_hi or item.name} (HS {pretty_code(item.hs6)})",
                    value=(
                        f"duty {percent(item.today_pct)} today, {percent(item.agreement_pct)} in year 1,"
                        f" {percent(item.agreement_year5_pct)} in year 5;"
                        f" EU imports {_big(item.eu_import_eur)}; buyers would save {_big(item.yearly_saving_eur)} per year"
                    ),
                    value_hi=(
                        f"शुल्क आज {percent(item.today_pct)}, वर्ष 1 में {percent(item.agreement_pct)},"
                        f" वर्ष 5 में {percent(item.agreement_year5_pct)}; EU का आयात {_big_hi(item.eu_import_eur)};"
                        f" खरीदारों की सालाना बचत {_big_hi(item.yearly_saving_eur)}"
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
        return ToolResult(
            tool="landed_cost",
            title=f"Landed cost in {result.country.name}",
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
            ],
            link="/landed-cost",
            data=result.model_dump(mode="json"),
        )

    async def search_notes(
        self,
        query: Annotated[str, Field(description="Question or keywords in English")],
        code: Annotated[str, Field(description="HS code, if the question is about one product")] = "",
    ) -> ToolResult:
        """Search curated notes about the agreement: dates, proof of origin, customs steps, EU rules, India's side."""
        hits = await self._services.knowledge.search([query], code=code, limit=5)
        return ToolResult(
            tool="search_notes",
            title=f"Notes about '{query}'",
            facts=[
                Fact(label=f"{hit.passage.title}: {hit.passage.heading}", value=hit.passage.text)
                for hit in hits
            ],
            data={"sources": [{"id": hit.passage.id, "links": hit.passage.sources} for hit in hits]},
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


def _group_summary(lines: Sequence[TariffLine], name: str, name_hi: str, start: date) -> tuple[str, str]:
    """One sentence for a product group whose lines have different duties."""
    spread = tariffs.summarise(lines)
    month, month_hi = f"{start:%B %Y}", _month_hi(start)
    if spread.treatment == "excluded":
        return (
            f"{name}: left out of the agreement, so today's EU duty stays.",
            f"{name_hi}: यह समझौते से बाहर है, इसलिए EU का आज का शुल्क बना रहेगा।",
        )
    if spread.treatment == "duty_free":
        return (
            f"{name}: free of EU duty from the first day of the agreement, which is expected to start in {month}.",
            f"{name_hi}: समझौते के पहले दिन से EU में कोई शुल्क नहीं। शुरुआत {month_hi} में अपेक्षित है।",
        )
    return (
        f"{name}: the duty depends on the exact 8-digit code. {spread.free_on_day_one} of {spread.lines} lines become"
        f" duty-free on the first day of the agreement, which is expected to start in {month}.",
        f"{name_hi}: शुल्क 8 अंकों के कोड पर निर्भर है। {spread.lines} में से {spread.free_on_day_one} लाइनें समझौते के पहले दिन"
        f" से शुल्क-मुक्त होंगी। शुरुआत {month_hi} में अपेक्षित है।",
    )


def _duty_summary(report: tariffs.SavingsResponse, name: str, name_hi: str) -> tuple[str, str]:
    start = f"{report.entry_into_force:%B %Y}"
    if report.today_eur == 0:
        return (
            f"{name}: already free of EU duty today, so the agreement does not change the duty.",
            f"{name_hi}: आज भी EU में कोई शुल्क नहीं है, इसलिए समझौते से शुल्क में बदलाव नहीं होगा।",
        )
    if report.total_saving_eur == 0:
        return (
            f"{name}: the agreement does not lower the EU duty.",
            f"{name_hi}: समझौते से EU शुल्क कम नहीं होगा।",
        )
    amount, value = euro(report.first_year_saving_eur), euro(report.value_eur)
    if report.first_year_saving_eur == 0:
        year = next(y.year for y in report.years if y.saving > 0)
        return (
            f"{name}: the duty falls below today's level from year {year} of the agreement.",
            f"{name_hi}: समझौते के वर्ष {year} से शुल्क आज के स्तर से कम होगा।",
        )
    return (
        f"{name}: your buyer would save {amount} of duty on a shipment of {value} in the first year of the agreement,"
        f" which is expected to start in {start}.",
        f"{name_hi}: समझौते के पहले वर्ष में {value} के माल पर आपके खरीदार का {amount} शुल्क बचेगा।"
        f" शुरुआत {_month_hi(report.entry_into_force)} में अपेक्षित है।",
    )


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
            value_hi=f"{report.entry_into_force.day} {_month_hi(report.entry_into_force)} (अनुमान, कानूनी तारीख नहीं)",
        ),
    ]
    facts += [Fact(label="Note", label_hi="ध्यान दें", value=note.en, value_hi=note.hi) for note in report.notes]
    return facts
