"""Today's GSP rates, including the older and lower ones that Article 7(3) of Regulation 978/2012 keeps alive."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from tradecore.duty import parse_duty
from tradecore.gsp import GspEntry, GspStatus, current_rate, reduced_rate
from tradecore.gsp_older import OlderEntry, OlderShare, older_share
from tradecore.reference import load_gsp


@pytest.mark.parametrize(
    ("product", "code", "normal", "today"),
    [
        ("frozen shrimp", "03061792", "12", "4.2"),
        ("prepared shrimp", "16052190", "20", "7"),
        ("instant coffee", "21011100", "9", "3.1"),
        ("handbags with a plastic surface", "42022210", "9.7", "3.3"),
        ("sports shoes", "64041100", "16.9", "11.8"),
        ("leather shoes", "64035999", "8", "4.5"),
        ("leather clothing", "42031000", "4", "0"),
        ("T-shirts", "61091000", "12", "9.6"),
        ("incense sticks", "33074100", "6.5", "0"),
    ],
)
def test_what_indian_exporters_pay_today(product: str, code: str, normal: str, today: str) -> None:
    rate = current_rate(load_gsp(), code, parse_duty(normal))
    assert rate.duty.ad_valorem == Decimal(today), product


def test_a_suspended_section_has_no_reduction() -> None:
    rate = current_rate(load_gsp(), "57024200", parse_duty("8"))
    assert (rate.status, rate.duty.ad_valorem) == (GspStatus.SUSPENDED, 8)


SENSITIVE = GspEntry("S-1b", "0307", "0307", sensitive=True)


def test_an_uncertain_older_rate_is_only_mentioned() -> None:
    entry = GspEntry("S-1b", "03075200", "03075200", True, older_share=Decimal("0.35"), older_is_sure=False)
    rate = current_rate([SENSITIVE, entry], "03075200", parse_duty("8"))
    assert rate.duty.ad_valorem == Decimal("4.5")
    assert "check TARIC" in rate.note


@given(rate=st.decimals("0", "75", places=1), share=st.sampled_from(["0.35", "0.70", "0.85"]))
def test_an_older_rate_can_only_help(rate: Decimal, share: str) -> None:
    older = GspEntry("S-1b", "0307", "0307", sensitive=True, older_share=Decimal(share))
    assert 0 <= reduced_rate(older, rate) <= reduced_rate(SENSITIVE, rate) <= rate


LISTS = [
    OlderEntry(3, "030613", partial=False),
    OlderEntry(2, "64", partial=False),
    OlderEntry(1, "640399", partial=False),
    OlderEntry(3, "09012100", partial=False),
    OlderEntry(2, "09011200", partial=False),
    OlderEntry(3, "4106", partial=True),
    OlderEntry(3, "03075910", partial=False),
    OlderEntry(2, "03075990", partial=False),
]
RENUMBERED = {"030617": frozenset({"030613"}), "030752": frozenset({"030759"})}


@pytest.mark.parametrize(
    ("why", "code", "expected"),
    [
        ("the code was 0306 13 in 1998", "03061792", OlderShare(Decimal("0.35"), True)),
        ("only the chapter is listed", "64041100", OlderShare(Decimal("0.70"), True)),
        ("a detailed line overrides its chapter", "64039911", OlderShare(Decimal("0.85"), True)),
        ("the same eight digits are listed", "09012100", OlderShare(Decimal("0.35"), True)),
        ("only a part of the heading is listed", "41062100", OlderShare(Decimal("0.35"), False)),
        ("the old code was split between two groups", "03075200", OlderShare(Decimal("0.35"), False)),
        ("the lists do not name it", "10063021", None),
    ],
)
def test_todays_codes_are_found_in_the_lists_of_1998(
    why: str, code: str, expected: OlderShare | None
) -> None:
    assert older_share(code, RENUMBERED, LISTS) == expected, why
