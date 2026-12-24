import pytest
from tradecore.naming import load_common_names, load_products, title_from_path


@pytest.mark.parametrize(
    ("path", "title"),
    [
        (
            "T-shirts, singlets and other vests, knitted or crocheted > Of cotton",
            "T-shirts, singlets and other vests, knitted or crocheted, of cotton",
        ),
        ("Rice > Husked (brown) rice", "Rice, husked"),
        ("Medicaments (excluding goods of heading 3002) > Other", "Medicaments (other)"),
        ("Natural honey", "Natural honey"),
    ],
)
def test_titles_are_short_and_keep_the_detail(path: str, title: str) -> None:
    assert title_from_path(path) == title


def test_every_curated_code_exists_in_the_tariff() -> None:
    known = {product.hs6 for product in load_products()}
    assert set(load_common_names()) <= known


def test_products_carry_indian_trade_terms() -> None:
    turmeric = next(p for p in load_products() if p.hs6 == "091030")
    assert turmeric.name == "Turmeric"
    assert "haldi" in turmeric.search_text
    assert "हल्दी" in turmeric.search_text
    assert turmeric.sector


def test_titles_fit_on_one_line() -> None:
    assert max(len(p.name) for p in load_products()) <= 160
