import httpx
import pytest
from fastapi import FastAPI
from niryat_api.limits import TokenBucket
from niryat_api.security import COOKIE, create_token, hash_password, read_token, verify_password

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


def test_token_bucket_refills_with_time() -> None:
    bucket = TokenBucket(per_minute=6, burst=2, max_keys=2)
    assert [bucket.allow("a", now=0) for _ in range(3)] == [True, True, False]
    assert not bucket.allow("a", now=5)
    assert bucket.allow("a", now=11)
    assert bucket.allow("b", now=11) and bucket.allow("c", now=11)
    assert len(bucket._buckets) == 2
