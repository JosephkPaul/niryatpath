from datetime import date

import httpx
import pytest
from helpers import SignUp
from niryat_api.database.models import Business
from niryat_api.services import Services
from sqlalchemy import delete

SHIRT = {
    "name": "Printed T-shirt",
    "code": "61091000",
    "ex_works_price": 5,
    "fob_price": 5.5,
    "operations": ["KNITTING_OR_CROCHETING", "MAKING_UP"],
    "materials": [
        {"name": "Chinese cotton yarn", "hs_code": "520524", "origin": "NON_ORIGINATING", "value": 2}
    ],
}
STATEMENT = {
    "product_description": "Men's cotton T-shirts, knitted",
    "hs_code": "6109",
    "criterion": "PSR",
    "invoice_number": "INV-77",
    "invoice_date": "2027-07-01",
    "place": "Tiruppur",
    "statement_date": "2027-07-02",
}


async def test_a_saved_product_remembers_its_verdict(asha: httpx.AsyncClient) -> None:
    created = (await asha.post("/api/v1/my/products", json=SHIRT)).json()
    checked = (await asha.post(f"/api/v1/my/products/{created['id']}/check")).json()
    assert checked["result"]["verdict"] == "QUALIFIES"
    assert (await asha.get("/api/v1/my/products")).json()[0]["last_verdict"] == "QUALIFIES"

    changed = await asha.put(f"/api/v1/my/products/{created['id']}", json={**SHIRT, "name": "New recipe"})
    assert changed.json()["last_verdict"] is None
    assert (await asha.delete(f"/api/v1/my/products/{created['id']}")).status_code == 204
    assert (await asha.get("/api/v1/my/products")).json() == []


async def test_a_price_that_would_be_saved_as_nothing_is_refused(asha: httpx.AsyncClient) -> None:
    """Found with random requests: one product with such a price, and the whole list could not be opened any more."""
    product = SHIRT | {"fob_price": "0.00001"}
    assert (await asha.post("/api/v1/my/products", json=product)).status_code == 422
    assert (await asha.post("/api/v1/my/products", json=SHIRT | {"fob_price": "0.0001"})).status_code == 201
    assert (await asha.get("/api/v1/my/products")).status_code == 200


async def test_products_need_a_real_code_and_materials(asha: httpx.AsyncClient) -> None:
    assert (await asha.post("/api/v1/my/products", json={**SHIRT, "code": "999999"})).status_code == 422
    empty = (await asha.post("/api/v1/my/products", json={**SHIRT, "materials": []})).json()
    assert (await asha.post(f"/api/v1/my/products/{empty['id']}/check")).status_code == 422


async def test_nobody_sees_the_products_of_another_business(asha: httpx.AsyncClient, sign_up: SignUp) -> None:
    created = (await asha.post("/api/v1/my/products", json=SHIRT)).json()
    ravi = await sign_up("Ravi")
    url = f"/api/v1/my/products/{created['id']}"
    assert (await ravi.get(url)).status_code == 404
    assert (await ravi.put(url, json=SHIRT)).status_code == 404
    assert (await ravi.delete(url)).status_code == 404
    assert (
        await ravi.post("/api/v1/my/statements", json={**STATEMENT, "product_id": created["id"]})
    ).status_code == 404


async def test_statement_follows_the_template_and_counts_up(asha: httpx.AsyncClient) -> None:
    await asha.put("/api/v1/auth/me/business", json={"name": "Asha Exports", "iec": "AABCU9603R"})
    first = (await asha.post("/api/v1/my/statements", json=STATEMENT)).json()["content"]
    second = (await asha.post("/api/v1/my/statements", json={**STATEMENT, "uses_origin_quota": True})).json()[
        "content"
    ]
    assert first["number"] == "AABCU9603R-2027-00001"
    assert second["number"] == "AABCU9603R-2027-00002"
    assert first["is_usable"] is True
    assert first["origin_criterion"] == "PSR"
    assert "Appendix 3-B-4" in second["origin_criterion"]
    assert date.fromisoformat(first["valid_until"]) == date(2028, 7, 1)
    assert len((await asha.get("/api/v1/my/statements")).json()) == 2


@pytest.mark.parametrize(
    ("change", "warning"),
    [({"statement_date": "2027-01-15"}, "not in force"), ({}, "Add your IEC")],
)
async def test_statement_warns_before_it_can_be_used(
    asha: httpx.AsyncClient, change: dict[str, str], warning: str
) -> None:
    content = (await asha.post("/api/v1/my/statements", json={**STATEMENT, **change})).json()["content"]
    assert content["is_usable"] is False
    assert any(warning in text for text in content["warnings"])


async def test_private_pages_need_a_session(client: httpx.AsyncClient) -> None:
    for path in ("/api/v1/my/products", "/api/v1/my/statements"):
        assert (await client.get(path)).status_code == 401


async def test_a_person_without_a_company_sees_empty_lists(
    asha: httpx.AsyncClient, services: Services
) -> None:
    """People of the live version are invited with their name and email address only."""
    async with services.database.session() as session:
        await session.execute(delete(Business))
    for path in ("/api/v1/my/products", "/api/v1/my/statements"):
        response = await asha.get(path)
        assert (response.status_code, response.json()) == (200, [])
    assert (await asha.post("/api/v1/my/products", json=SHIRT)).status_code == 404
    await asha.put("/api/v1/auth/me/business", json={"name": "Asha Exports"})
    assert (await asha.post("/api/v1/my/products", json=SHIRT)).status_code == 201
