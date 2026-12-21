from tradecore.comext import build_url, download, parse_sdmx_csv

SAMPLE = """DATAFLOW,LAST UPDATE,freq,reporter,partner,product,flow,indicators,TIME_PERIOD,OBS_VALUE
ESTAT,x,A,EU27_2020,IN,610910,1,QUANTITY_IN_100KG,2025,2000
ESTAT,x,A,EU27_2020,IN,610910,1,VALUE_IN_EUROS,2025,5000000
ESTAT,x,A,EU27_2020,BD,610910,1,VALUE_IN_EUROS,2025,
"""


def test_indicators_are_pivoted_and_blanks_skipped() -> None:
    rows = list(parse_sdmx_csv(SAMPLE))
    assert len(rows) == 1
    assert (rows[0].value_eur, rows[0].quantity_100kg) == (5_000_000, 2000)


def test_products_are_split_into_batches() -> None:
    urls: list[str] = []

    def fetch(url: str) -> str:
        urls.append(url)
        return SAMPLE

    list(download([f"{n:06d}" for n in range(5)], fetch, since=2023, batch_size=2, workers=1))
    assert len(urls) == 3
    assert urls[0] == build_url(
        ["000000", "000001"], ["IN", "BD", "CN", "PK", "TR", "VN", "EXT_EU27_2020"], 2023
    )
