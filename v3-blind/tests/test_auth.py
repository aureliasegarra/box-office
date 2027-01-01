import pytest
from sqlalchemy import text

from app.services.auth import MAX_LOGIN_FAILURES

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
ACCOUNT = {"email": "Ada@Example.com", "password": "correct-horse-battery"}


def credentials(email=ACCOUNT["email"], password=ACCOUNT["password"]):
    return {"username": email, "password": password}


async def test_register_login_me_logout(anonymous, db):
    created = await anonymous.post(REGISTER, json=ACCOUNT)
    assert created.status_code == 201
    assert created.json()["email"] == "ada@example.com"
    assert "password" not in created.text

    login = await anonymous.post(LOGIN, data=credentials("ADA@example.com"))
    assert login.status_code == 200
    assert login.headers["cache-control"] == "no-store"
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert (await anonymous.get(ME, headers=headers)).json()["email"] == "ada@example.com"

    stored = (await db.execute(text("SELECT password_hash FROM users"))).scalar_one()
    assert stored.startswith("$argon2id$")
    stored_token = (await db.execute(text("SELECT token_hash FROM user_sessions"))).scalar_one()
    assert token.encode() not in stored_token

    assert (await anonymous.post("/api/v1/auth/logout", headers=headers)).status_code == 204
    assert (await anonymous.get(ME, headers=headers)).status_code == 401


async def test_email_is_unique_whatever_the_case(anonymous):
    assert (await anonymous.post(REGISTER, json=ACCOUNT)).status_code == 201
    again = await anonymous.post(REGISTER, json={**ACCOUNT, "email": "ADA@EXAMPLE.COM"})
    assert again.status_code == 409
    assert again.json()["code"] == "email_taken"


@pytest.mark.parametrize(
    "change", [{"email": "nope"}, {"password": "s3cr3t"}, {"password": "x" * 129}]
)
async def test_invalid_registration_never_echoes_the_password(anonymous, change):
    body = {**ACCOUNT, **change}
    response = await anonymous.post(REGISTER, json=body)
    assert response.status_code == 422
    assert body["password"] not in response.text


async def test_wrong_password_and_unknown_email_look_the_same(anonymous):
    await anonymous.post(REGISTER, json=ACCOUNT)
    wrong = await anonymous.post(LOGIN, data=credentials(password="wrong"))
    unknown = await anonymous.post(LOGIN, data=credentials(email="bob@example.com"))
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_login_is_throttled_after_repeated_failures(anonymous, db):
    await anonymous.post(REGISTER, json=ACCOUNT)
    for _ in range(MAX_LOGIN_FAILURES):
        response = await anonymous.post(LOGIN, data=credentials(password="wrong"))
        assert response.status_code == 401
    assert (await anonymous.post(LOGIN, data=credentials())).status_code == 429

    await db.execute(text("UPDATE login_failures SET created_at = now() - interval '16 minutes'"))
    await db.commit()
    assert (await anonymous.post(LOGIN, data=credentials())).status_code == 200


async def test_expired_session_is_refused(fan, db):
    assert (await fan.get(ME)).status_code == 200
    await db.execute(text("UPDATE user_sessions SET expires_at = now()"))
    await db.commit()
    assert (await fan.get(ME)).status_code == 401


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", ME),
        ("POST", "/api/v1/auth/logout"),
        ("GET", "/api/v1/reservations"),
        ("POST", "/api/v1/reservations"),
        ("GET", "/api/v1/reservations/00000000-0000-0000-0000-000000000000"),
        ("POST", "/api/v1/reservations/00000000-0000-0000-0000-000000000000/payment"),
        ("GET", "/api/v1/tickets"),
        ("GET", "/api/v1/tickets/00000000-0000-0000-0000-000000000000"),
    ],
)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer forged"}])
async def test_private_routes_require_login(anonymous, method, path, headers):
    body = {"category_id": 1, "quantity": 1} if method == "POST" else None
    response = await anonymous.request(method, path, headers=headers, json=body)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
