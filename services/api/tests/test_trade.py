from typing import Any

import httpx
import pytest
from niryat_api.assistant.toolbox import Toolbox
from niryat_api.services import Services


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("haldi", "091030"),
        ("हल्दी", "091030"),
        ("cotton t-shirts", "610910"),
        ("61.09.10", "610910"),
        ("basmati", "100630"),
        ("agarbatti", "330741"),
        ("tumeric", "091030"),
        ("kolhapuri chappal", "640320"),
    ],
)
async def test_people_find_products_with_their_own_words(
    client: httpx.AsyncClient, query: str, expected: str
) -> None:
    response = await client.get("/api/v1/products/search", params={"q": query})
    assert expected in [match["hs6"] for match in response.json()][:3]


async def test_product_groups_with_several_duties_are_explained(services: Services) -> None:
    shrimp = await Toolbox(services).duty_savings("030617")
    assert "depends on the exact 8-digit code" in shrimp.summary
    duty = next(fact.value for fact in shrimp.facts if "0306 17 92" in fact.label)
    assert duty.startswith("12 %, or 4.2 % with GSP today.")

    rice = await Toolbox(services).duty_savings("100630")
    assert "left out of the agreement" in rice.summary


async def test_a_t_shirt_becomes_duty_free_on_day_one(client: httpx.AsyncClient) -> None:
    product = (await client.get("/api/v1/products/61091000")).json()
    assert product["duty"]["treatment"] == "duty_free"
    assert product["duty"]["normal_max_pct"] == 12
    assert product["market"]["rank"] >= 1

    savings = (await client.post("/api/v1/savings", json={"code": "61091000", "value_eur": 50_000})).json()
    assert savings["normal_duty_eur"] == 6000
    assert savings["years"][0]["duty_payable"] == 0
    assert savings["first_year_saving_eur"] == savings["today_eur"]


async def test_a_group_with_several_rates_asks_for_the_exact_code(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/savings", json={"code": "030617", "value_eur": 1000})
    assert response.status_code == 422
    assert "03061792" in response.json()["choices"]


async def test_duty_by_weight_needs_the_weight(client: httpx.AsyncClient) -> None:
    body = {"code": "10063098", "value_eur": 10_000}
    missing = await client.post("/api/v1/savings", json=body)
    assert missing.status_code == 422
    assert "weight" in missing.json()["detail"]
    complete = await client.post("/api/v1/savings", json={**body, "net_weight_kg": 10_000})
    assert complete.json()["today_eur"] == 1750
    assert complete.json()["total_saving_eur"] == 0  # rice is excluded from the agreement


async def test_unknown_products_give_a_helpful_answer(client: httpx.AsyncClient) -> None:
    for path in ("/api/v1/products/999999", "/api/v1/origin/rules/999999"):
        response = await client.get(path)
        assert response.status_code == 404
        assert "999999" in response.json()["detail"]
    guided = await client.post("/api/v1/origin/guide", json={"case": {"hs_code": "999999"}})
    assert guided.status_code == 404
    assert (await client.get("/api/v1/products/abc")).status_code == 422


async def test_landed_cost_uses_the_duty_of_the_product(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/landed-cost",
        json={
            "code": "61091000",
            "destination": "DE",
            "goods_value_eur": 50_000,
            "freight_eur": 2_000,
            "insurance_eur": 200,
            "handling_eur": 1_500,
            "net_weight_kg": 4_000,
            "units": 20_000,
            "uses_gsp": False,
        },
    )
    cost = response.json()
    assert response.status_code == 200, cost
    assert cost["today"]["duty"] == 6264
    assert cost["under_agreement"]["duty"] == 0
    assert cost["buyer_saves"] == 6264
    assert cost["country"]["name"] == "Germany"


async def test_landed_cost_needs_an_eu_country(client: httpx.AsyncClient) -> None:
    body = {"code": "61091000", "destination": "CH", "goods_value_eur": 1, "net_weight_kg": 1}
    assert (await client.post("/api/v1/landed-cost", json=body)).status_code == 422
    assert len((await client.get("/api/v1/countries")).json()) == 27


async def test_origin_rules_come_in_plain_words(client: httpx.AsyncClient) -> None:
    rules = (await client.get("/api/v1/origin/rules/610910")).json()
    assert any("knitting" in option for option in rules["rules"][0]["options"])
    assert "KNITTING_OR_CROCHETING" in " ".join(step["code"] for step in rules["operations"])
    assert rules["simple_operations"]


async def test_origin_check_explains_the_verdict(client: httpx.AsyncClient) -> None:
    result = (
        await client.post(
            "/api/v1/origin/check",
            json={
                "hs_code": "610910",
                "ex_works_price": 5,
                "fob_price": 5.5,
                "materials": [
                    {
                        "name": "Chinese cotton yarn",
                        "hs_code": "520524",
                        "origin": "NON_ORIGINATING",
                        "value": 2,
                    }
                ],
                "operations": ["KNITTING_OR_CROCHETING", "MAKING_UP"],
            },
        )
    ).json()
    assert result["verdict"] == "QUALIFIES"
    assert result["criterion"] == "PSR"
    assert result["rules"][0]["alternatives"][0]["checks"]


async def test_the_guided_origin_check_asks_one_question_at_a_time(client: httpx.AsyncClient) -> None:
    async def guide(**body: Any) -> dict[str, Any]:
        response = await client.post("/api/v1/origin/guide", json=body)
        assert response.status_code == 200, response.text
        found: dict[str, Any] = response.json()
        return found

    start = await guide(case={"hs_code": "610910"})
    assert start["result"] is None
    assert start["question"]["id"] == "steps"
    assert start["question"]["text"]["en"].startswith("Cotton T-shirts")

    knitting = start["question"]["choices"][0]["facts"]
    done = await guide(case=start["case"], facts=knitting)
    assert done["question"] is None
    assert done["result"]["data"]["verdict"] == done["case"]["verdict"] == "QUALIFIES"
    assert done["case"]["known_from"]["operations"] == "tapped"
    # The page saves this request, so it has to lead to the same verdict.
    checked = await client.post("/api/v1/origin/check", json=done["production"])
    assert checked.json()["verdict"] == "QUALIFIES"


async def test_the_guided_origin_check_accepts_that_nobody_knows(client: httpx.AsyncClient) -> None:
    case: dict[str, Any] = {"hs_code": "610910"}
    facts: dict[str, Any] = {}
    for _ in range(8):
        found = (await client.post("/api/v1/origin/guide", json={"case": case, "facts": facts})).json()
        if found["question"] is None:
            break
        case, facts = found["case"], found["question"]["choices"][-1]["facts"]
    assert found["case"]["verdict"] == "NEEDS_REVIEW"
    assert any(fact["label"] == "Find out" for fact in found["result"]["facts"])


async def test_requirements_separate_current_and_future_rules(client: httpx.AsyncClient) -> None:
    leather = (await client.get("/api/v1/requirements/420221")).json()
    assert leather[0]["severity"] == "blocker"
    assert all(rule["source_url"].startswith("https://") for rule in leather)
    assert {rule["is_upcoming"] for rule in leather} == {True, False}


async def test_opportunities_are_ranked_filtered_and_counted(client: httpx.AsyncClient) -> None:
    page = (await client.get("/api/v1/opportunities", params={"sort": "saving", "limit": 5})).json()
    savings = [item["yearly_saving_eur"] for item in page["items"]]
    assert savings == sorted(savings, reverse=True)
    assert page["total"] > 5000

    sectors = (await client.get("/api/v1/sectors")).json()
    marine = (await client.get("/api/v1/opportunities", params={"sector": sectors[0]["sector"]})).json()
    assert {item["sector"] for item in marine["items"]} == {sectors[0]["sector"]}
    assert sum(sector["products"] for sector in sectors) == page["total"]


async def test_health_and_security_headers(client: httpx.AsyncClient) -> None:
    ready = await client.get("/readyz")
    assert ready.json()["ready"] and ready.json()["rules_engine"]
    assert ready.headers["x-frame-options"] == "DENY"
    assert ready.headers["x-request-id"]
    assert "niryat_http_request_seconds" in (await client.get("/metrics")).text
    echoed = await client.get("/healthz", headers={"x-request-id": "trace-1"})
    assert echoed.headers["x-request-id"] == "trace-1"


async def test_a_duty_by_weight_is_not_shown_as_zero(client: httpx.AsyncClient) -> None:
    rice = (await client.get("/api/v1/products/100630")).json()["market"]
    shirts = (await client.get("/api/v1/products/610910")).json()["market"]
    assert rice["today_pct"] == 0
    assert (rice["has_other_charges"], shirts["has_other_charges"]) == (True, False)
    assert shirts["india_eur_per_kg"] > 1
