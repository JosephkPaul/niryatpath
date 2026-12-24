"""The sentences of the tools must not say more than the data behind them."""

from __future__ import annotations

from decimal import Decimal

import pytest
from niryat_api.assistant.guard import check_answer
from niryat_api.assistant.schemas import Fact, ToolResult
from niryat_api.assistant.summaries import market_summary, not_included
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.domain.landed_cost import LandedCostRequest
from niryat_api.domain.markets import OpportunityInfo
from niryat_api.plans.checks import missing_rival
from niryat_api.services import Services
from tradecore.reference import load_partners

FORBIDDEN = ("your strongest rival", "सबसे बड़ा प्रतिस्पर्धी", "வலுவான போட்டியாளர்")


async def test_a_rival_is_only_the_first_of_the_five_countries_we_compare(services: Services) -> None:
    """Ecuador sells far more shrimp to the EU than Vietnam, but our statistics do not have it."""
    assert len(load_partners()) - 1 == 5  # India and five others: the sentences say "five"
    shrimp = await Toolbox(services).market_position("030617")
    assert "Of the five countries we compare with India, Vietnam sells most: 7.2%." in shrimp.summary
    said = " ".join([shrimp.summary, shrimp.summary_hi, shrimp.summary_ta, shrimp.as_text()])
    assert not [words for words in FORBIDDEN if words in said.lower()]
    rival = next(fact for fact in shrimp.facts if fact.value.startswith("Vietnam"))
    assert "five countries we compare" in rival.label
    assert "Other countries can sell more" in rival.value


async def test_the_export_plan_still_finds_the_rival(services: Services) -> None:
    shirts = await Toolbox(services).market_position("610910")
    assert missing_rival("The market is large.", [shirts])
    assert not missing_rival("Of the five countries we compare, Bangladesh sells most.", [shirts])


@pytest.mark.parametrize(("country", "share"), [(None, None), ("VN", 0.0), ("VN", 0.0004)])
async def test_a_rival_without_a_visible_share_is_left_out(
    services: Services, country: str | None, share: float | None
) -> None:
    known = await Toolbox(services).market_position("030617")
    info = OpportunityInfo.model_validate(known.data | {"top_rival": country, "rival_share": share})
    assert "five countries" not in market_summary(info).en


@pytest.mark.parametrize(
    ("answer", "is_fine"),
    [
        ("Your strongest rival in the EU is Vietnam with 7.2%.", False),
        ("Vietnam is the biggest supplier of shrimp to the EU, with 7.2%.", False),
        ("आपका सबसे बड़ा प्रतिस्पर्धी वियतनाम है, 7.2% के साथ।", False),
        ("Of the five countries we compare, Vietnam is the strongest rival with 7.2%.", True),
        ("Vietnam sells 7.2% of the shrimp that the EU buys.", True),
        ("Your main market is Spain, and Vietnam sells 7.2% there.", True),
    ],
)
def test_nobody_is_called_the_biggest_rival_of_all(answer: str, is_fine: bool) -> None:
    market = ToolResult(
        tool="market_position", title="EU market", facts=[Fact(label="Vietnam", value="7.2%")]
    )
    problems = check_answer(answer, question="Who are my rivals?", results=[market], sources=[])
    assert not problems if is_fine else "five countries" in " ".join(problems)


async def test_the_cost_for_the_buyer_names_what_is_missing(services: Services) -> None:
    shipment = LandedCostRequest(
        code="610910", destination="DE", goods_value_eur=Decimal(50_000), net_weight_kg=Decimal(3113)
    )
    cost = await Toolbox(services).landed_cost(shipment)
    assert "goods and duty cost EUR 54,800 today and EUR 50,000 under the agreement" in cost.summary
    assert cost.summary.endswith("Not included: freight, insurance, port costs and import VAT.")
    assert "in total" not in cost.summary

    known = shipment.model_copy(update={"freight_eur": Decimal(900), "insurance_eur": Decimal(100)})
    assert not_included(known).en == "port costs and import VAT"


async def test_the_best_opportunities_are_our_own_ranking(services: Services) -> None:
    best = await Toolbox(services).best_opportunities()
    assert best.summary.startswith("These products are at the top of our ranking")
    assert all("on what India sells there today" in fact.value for fact in best.facts)


async def test_the_number_of_rules_is_the_length_of_our_list(services: Services) -> None:
    rules = await Toolbox(services).eu_requirements("610910")
    count = len(rules.data["requirements"])
    assert rules.summary.startswith(f"We list {count} EU rules for this product.")
