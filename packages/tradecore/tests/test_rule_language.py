from tradecore.psr import covers, rules_for
from tradecore.reference import load_rules
from tradecore.rule_language import hs_codes_in, parse_alternatives, tidy_rule


def kinds(text: str) -> list[list[str]]:
    return [[r.kind for r in alternative] for alternative in parse_alternatives(text)]


def test_alternatives_and_conjunctions() -> None:
    assert kinds("CTH and MaxNOM 50 % (EXW); or CTH and Min QVC 55 % (FOB).") == [
        ["CTH", "MAX_NOM"],
        ["CTH", "MIN_QVC"],
    ]


def test_footnote_markers_are_dropped_but_chapter_numbers_survive() -> None:
    assert tidy_rule("CTH; or Min QVC 55 % (FOB)1 2.") == "CTH; or Min QVC 55 % (FOB)."
    rule = parse_alternatives("CTH except from non-originating materials of chapter 4.")
    assert rule[0][0].codes == ["04"]


def test_process_combinations_are_expanded() -> None:
    rule = parse_alternatives(
        "Weaving, knitting or crocheting combined with making-up including cutting of fabric."
    )
    assert rule[0][0].any_of == [["WEAVING", "MAKING_UP"], ["KNITTING_OR_CROCHETING", "MAKING_UP"]]


def test_making_up_joined_with_and_is_a_further_step() -> None:
    assert parse_alternatives("Knitting and making-up in one operation")[0][0].any_of == [
        ["KNITTING_OR_CROCHETING", "MAKING_UP"]
    ]
    sacks = (
        "Extrusion of man-made fibres, combined with weaving or with knitting and making-up including cutting"
    )
    assert parse_alternatives(sacks)[0][0].any_of == [
        ["EXTRUSION", "WEAVING", "MAKING_UP"],
        ["EXTRUSION", "KNITTING_OR_CROCHETING", "MAKING_UP"],
    ]


def test_standalone_printing_carries_its_value_cap() -> None:
    process, cap = parse_alternatives(
        "Making-up including cutting of fabric preceded by printing (as standalone operation)"
    )[0]
    assert process.any_of == [["PRINTING_STANDALONE", "MAKING_UP"]]
    assert (cap.kind, cap.pct, cap.pct_fob, cap.codes) == ("MAX_VALUE", 50, 45, [])


def test_conditions_in_a_list_must_all_hold() -> None:
    """Biscuits (19.05): reading the list as alternatives would wrongly pass almost any recipe."""
    rule = next(r for r in load_rules() if r["hsFrom"] == "1905")
    assert [r["kind"] for r in rule["alternatives"][0]] == ["CTH", "MAX_WEIGHT", "MAX_WEIGHT"]
    assert len(rule["alternatives"]) == 1


def test_exceptions_become_reliefs() -> None:
    rule = parse_alternatives("CTH, however, non-originating mustard flour or meal may be used.")
    assert rule[0][0].kind == "CTH"
    assert "mustard" in rule[0][0].relief


def test_embroidered_garments_have_a_value_cap() -> None:
    text = (
        "Making up combined with embroidery, provided that the value of non-originating unembroidered fabric used "
        "does not exceed 40 % of the EXW or 35 % of the FOB of the product"
    )
    process, cap = parse_alternatives(text)[0]
    assert process.any_of == [["MAKING_UP", "EMBROIDERY"]]
    assert (cap.kind, cap.pct, cap.pct_fob) == ("MAX_VALUE", 40, 35)


def test_hs_codes_with_ranges_and_chapters() -> None:
    assert hs_codes_in("headings 10.06, 11.01 to 11.08") == ["1006", "1101-1108"]
    assert hs_codes_in("chapters 2, 3 and 16") == ["02", "03", "16"]


def test_every_eu_product_has_a_rule_except_two_the_annex_leaves_out() -> None:
    from tradecore.reference import load_lines

    rules = load_rules()
    missing = {line["hs6"] for line in load_lines("EU") if not rules_for(rules, line["hs6"])}
    assert missing == {"200897", "200899"}


def test_ranges_may_mix_digit_levels() -> None:
    rule = {"hsFrom": "200819", "hsTo": "200880"}
    assert covers(rule, "2008.40")
    assert not covers(rule, "200811")
    assert not covers(rule, "200891")


def test_few_rules_need_a_human() -> None:
    manual = [r["id"] for r in load_rules() for a in r["alternatives"] for q in a if q["kind"] == "MANUAL"]
    assert len(manual) <= 22
