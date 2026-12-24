"""How the app remembers what a user said over several messages."""

from __future__ import annotations

from datetime import date

from niryat_api.assistant.case import UNNAMED_MATERIAL, Case, CaseFacts, Material, case_words, merge

SHIRTS = Case(product="cotton T-shirts", hs_code="610910")


def _said(case: Case, **facts: object) -> Case:
    return merge(case, CaseFacts.model_validate(facts), "said")


def test_facts_add_up_and_remember_their_source() -> None:
    case = _said(Case(), product="T-shirts", destination="DE")
    case = merge(case, CaseFacts(operations=["MAKING_UP"]), "tapped")
    assert (case.product, case.destination, case.operations) == ("T-shirts", "DE", ["MAKING_UP"])
    assert case.known_from == {"product": "said", "destination": "said", "operations": "tapped"}


def test_an_empty_answer_forgets_nothing() -> None:
    case = _said(SHIRTS, destination="DE", operations=["MAKING_UP"])
    assert merge(case, CaseFacts(), "said") == case


def test_assumptions_only_fill_gaps_and_give_way() -> None:
    case = _said(SHIRTS, destination="FR")
    case = merge(case, CaseFacts(destination="DE", value_eur=10_000), "assumed")
    assert (case.destination, case.value_eur) == ("FR", 10_000)
    assert case.known_from["value_eur"] == "assumed"
    case = _said(case, value_eur=50_000)
    assert (case.value_eur, case.known_from["value_eur"]) == (50_000, "said")


def test_an_assumed_weight_goes_when_the_value_changes() -> None:
    case = merge(SHIRTS, CaseFacts(value_eur=10_000, net_weight_kg=700), "assumed")
    assert _said(case, value_eur=50_000).net_weight_kg is None
    said = _said(SHIRTS, net_weight_kg=700)
    assert _said(said, value_eur=50_000).net_weight_kg == 700


def test_another_product_keeps_the_buyer_and_forgets_the_production() -> None:
    case = _said(
        SHIRTS,
        destination="DE",
        business_name="Lotus",
        operations=["MAKING_UP"],
        all_indian=True,
        unsure=["share"],
    )
    case = case.model_copy(update={"verdict": "QUALIFIES", "criterion": "PSR"})
    case = _said(case, product="leather bags")
    assert (case.product, case.hs_code, case.destination, case.business_name) == (
        "leather bags",
        "",
        "DE",
        "Lotus",
    )
    assert (case.operations, case.all_indian, case.verdict, case.unsure) == (None, None, "", [])


def test_the_same_product_in_other_words_changes_nothing() -> None:
    case = _said(SHIRTS, operations=["MAKING_UP"])
    assert _said(case, product="shirts").operations == ["MAKING_UP"]


def test_materials_are_joined_by_name_and_never_lost() -> None:
    case = _said(
        SHIRTS, materials=[Material(name="yarn"), Material(name="button", origin="other", country="CN")]
    )
    case = _said(case, materials=[Material(name="cotton yarn", origin="other", country="CN")])
    assert [(m.name, m.country) for m in case.materials] == [("cotton yarn", "CN"), ("button", "CN")]
    assert case.all_indian is False


def test_names_replace_the_unnamed_material() -> None:
    case = _said(SHIRTS, materials=[Material(name=UNNAMED_MATERIAL, origin="other")])
    case = _said(case, materials=[Material(name="zip", origin="other")])
    assert [m.name for m in case.materials] == ["zip"]


def test_everything_indian_takes_back_foreign_materials() -> None:
    case = _said(SHIRTS, materials=[Material(name="yarn", origin="other")], foreign_share_pct=30)
    case = _said(case, all_indian=True)
    assert (case.materials, case.foreign_share_pct) == ([], None)


def test_only_the_product_from_abroad_contradicts_grown_in_india() -> None:
    shrimp = _said(Case(product="shrimp", hs_code="030617"), wholly_obtained=True)
    bags = _said(shrimp, materials=[Material(name="plastic bags", origin="other")])
    assert bags.wholly_obtained is True
    vietnam = _said(shrimp, materials=[Material(name="shrimp", origin="other", country="VN")])
    assert vietnam.wholly_obtained is None


def test_new_production_facts_take_the_verdict_back() -> None:
    case = SHIRTS.model_copy(update={"verdict": "QUALIFIES", "criterion": "PSR"})
    assert _said(case, destination="FR").verdict == "QUALIFIES"
    assert _said(case, operations=["MAKING_UP"]).verdict == ""


def test_an_answer_ends_only_its_own_doubt() -> None:
    case = _said(SHIRTS, unsure=["imports", "material_origin", "steps"])
    case = _said(case, materials=[Material(name="button", origin="india")])
    assert case.unsure == ["imports", "steps"]
    assert _said(case, operations=["MAKING_UP"]).unsure == ["imports"]


def test_the_case_in_words_marks_assumptions_and_hides_the_stand_in_for_more() -> None:
    case = merge(SHIRTS, CaseFacts(destination="DE"), "assumed")
    case = _said(case, foreign_share_pct=100, invoice_date=date(2027, 3, 1))
    words = case_words(case)
    assert "Country of the buyer: Germany (assumed)" in words
    assert "Invoice date: 01 March 2027" in words
    assert "100" not in words
    assert "at most 50 % of the price" in case_words(_said(case, foreign_share_pct=50))
