import httpx
import pytest
from fastapi import FastAPI
from niryat_api.database.models import RateLimit
from niryat_api.limits import client_address
from niryat_api.security import COOKIE, create_token, hash_password, read_token, verify_password
from niryat_api.services import Services
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from starlette.requests import Request

ACCOUNT = {"email": "ravi@example.com", "password": "correct horse battery", "name": "Ravi"}


async def test_sign_up_sign_out_and_sign_in(client: httpx.AsyncClient) -> None:
    created = await client.post("/api/v1/auth/register", json=ACCOUNT)
    assert created.status_code == 201
    assert "httponly" in created.headers["set-cookie"].lower()
    assert "password" not in created.text

    me = await client.get("/api/v1/auth/me")
    assert me.json()["business"]["name"] == "Ravi"

    await client.post("/api/v1/auth/logout")
    assert (await client.get("/api/v1/auth/me")).status_code == 401

    again = await client.post(
        "/api/v1/auth/login", json={"email": "RAVI@example.com", "password": ACCOUNT["password"]}
    )
    assert again.status_code == 200
    assert (await client.post("/api/v1/auth/register", json=ACCOUNT)).status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"email": "nobody@example.com", "password": "correct horse battery"},
        {"email": "ravi@example.com", "password": "wrong"},
    ],
)
async def test_unknown_email_and_wrong_password_look_the_same(
    client: httpx.AsyncClient, body: dict[str, str]
) -> None:
    response = await client.post("/api/v1/auth/login", json=body)
    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"] == "The email or the password is wrong."


async def test_weak_password_is_refused_with_the_field_name(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/auth/register", json={**ACCOUNT, "password": "short"})
    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "password"


async def test_cookie_alone_cannot_change_anything(asha: httpx.AsyncClient, app: FastAPI) -> None:
    """Cross-site request forgery: another site can make the browser send the cookie, but not our header."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as other_site:
        other_site.cookies.set(COOKIE, asha.cookies[COOKIE])
        forged = await other_site.put("/api/v1/auth/me/business", json={"name": "Stolen"})
        assert forged.status_code == 403
        as_program = await other_site.get(
            "/api/v1/auth/me", headers={"authorization": f"Bearer {asha.cookies[COOKIE]}"}
        )
        assert as_program.status_code == 200


async def test_business_profile_checks_the_iec(asha: httpx.AsyncClient) -> None:
    bad = await asha.put("/api/v1/auth/me/business", json={"name": "Asha", "iec": "123"})
    assert bad.status_code == 422
    good = await asha.put("/api/v1/auth/me/business", json={"name": "Asha", "iec": "aabcu9603r"})
    assert good.json()["business"]["iec"] == "AABCU9603R"


async def test_a_browser_stores_no_answer_of_the_api(asha: httpx.AsyncClient) -> None:
    """Otherwise a shared computer still has the profile in the folder of its browser after signing out."""
    assert (await asha.get("/api/v1/auth/me")).headers["cache-control"] == "no-store"


async def test_deleting_the_account_ends_the_session(asha: httpx.AsyncClient) -> None:
    token = asha.cookies[COOKIE]
    assert (await asha.delete("/api/v1/auth/me")).status_code == 204
    gone = await asha.get("/api/v1/auth/me", headers={"authorization": f"Bearer {token}"})
    assert gone.status_code == 401


def test_password_hashes_are_salted_and_verified() -> None:
    first, second = hash_password("secret phrase"), hash_password("secret phrase")
    assert first != second
    assert verify_password("secret phrase", first)
    assert not verify_password("other", first)
    assert not verify_password("no such user", None)


def test_tokens_expire_and_cannot_be_forged() -> None:
    import uuid

    from niryat_api.errors import Unauthorized

    user = uuid.uuid4()
    key = "k" * 40
    assert read_token(create_token(user, key, 5), key) == user
    for token, used_key in (
        (create_token(user, key, -5), key),
        (create_token(user, "x" * 40, 5), key),
        ("junk", key),
    ):
        with pytest.raises(Unauthorized):
            read_token(token, used_key)


async def test_an_error_of_the_database_does_not_repeat_the_values(services: Services) -> None:
    """Its text ends up in the log, and the values are emails, names and password hashes."""
    with pytest.raises(DBAPIError) as error:
        async with services.database.session() as session:
            await session.execute(text("SELECT :email FROM no_such_table"), {"email": "asha@example.com"})
    assert "no_such_table" in str(error.value)
    assert "asha@example.com" not in str(error.value)


async def test_a_text_that_postgresql_refuses_is_not_our_error(
    client: httpx.AsyncClient, services: Services
) -> None:
    """A zero byte is valid JSON, and SQLite stores it. A 500 would set off the alarm for errors."""
    body = {**ACCOUNT, "email": "zero@example.com", "name": "Ravi\0"}
    created = await client.post("/api/v1/auth/register", json=body)
    found = await client.get("/api/v1/opportunities", params={"sector": "ab\0cd"})
    refused = services.settings.is_postgres
    assert (created.status_code, found.status_code) == ((422, 422) if refused else (201, 200))


# --- protection against guessing --------------------------------------------------------------------------------------


async def test_attempts_count_in_a_sliding_window(services: Services) -> None:
    async def tries(number: int, now: float, key: str = "email:a@example.com") -> list[bool]:
        return [await services.limiter.allow(key, limit=4, seconds=100, now=now) for _ in range(number)]

    assert await tries(5, now=1000) == [True] * 4 + [False]
    assert await tries(1, now=1000, key="email:b@example.com") == [True]
    # Halfway through the next window, half of the five old hits still count.
    assert await tries(2, now=1150) == [True, False]
    assert await tries(4, now=1300) == [True] * 4
    async with services.database.session() as session:
        keys = set(await session.scalars(select(RateLimit.key)))
    assert not any("@" in key for key in keys)


async def test_many_wrong_passwords_lock_only_this_email(client: httpx.AsyncClient) -> None:
    async def attempt(email: str) -> int:
        body = {"email": email, "password": "wrong password"}
        return (await client.post("/api/v1/auth/login", json=body)).status_code

    assert [await attempt("victim@example.com") for _ in range(12)] == [401] * 10 + [429] * 2
    assert await attempt("other@example.com") == 401


async def test_a_closed_installation_makes_no_accounts(
    client: httpx.AsyncClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services.settings, "allow_signup", False)
    person = {"email": "x@example.com", "password": "a long password", "name": "X"}
    assert (await client.post("/api/v1/auth/guest")).status_code == 403
    assert (await client.post("/api/v1/auth/register", json=person)).status_code == 403


async def test_guests_do_not_lock_each_other_out(client: httpx.AsyncClient, services: Services) -> None:
    visits = services.settings.sign_in_limit_email + 2
    codes = [(await client.post("/api/v1/auth/guest?locale=en")).status_code for _ in range(visits)]
    assert codes == [201] * visits


@pytest.mark.parametrize(
    ("header", "sent", "expected"),
    [
        ("", {"x-real-ip": "6.6.6.6"}, "10.0.0.1"),  # nobody told us to trust this header
        (
            "x-forwarded-for",
            {"x-forwarded-for": "6.6.6.6, 203.0.113.7"},
            "203.0.113.7",
        ),  # the last one is ours
        ("x-viewer-ip", {}, "10.0.0.1"),
    ],
)
def test_the_address_comes_from_the_trusted_proxy(header: str, sent: dict[str, str], expected: str) -> None:
    headers = [(name.encode(), value.encode()) for name, value in sent.items()]
    request = Request({"type": "http", "headers": headers, "client": ("10.0.0.1", 1234)})
    assert client_address(request, header) == expected
