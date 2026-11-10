from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest

from app.core.config import Settings
from app.services.mailer import MemoryMailer
from tests.conftest import PASSWORD, bearer, signup

CSRF = {"X-Requested-With": "SlideShift"}


async def test_signup_returns_token_and_sets_http_only_cookie(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/auth/signup",
        json={
            "full_name": "Zahraa Salloum",
            "email": "  Zahraa@Mail.AUB.edu ",
            "password": PASSWORD,
            "accept_terms": True,
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["email"] == "zahraa@mail.aub.edu"
    assert body["user"]["role"] == "lecturer"
    assert "password" not in response.text
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/api/v1/auth" in cookie
    assert response.headers["cache-control"] == "no-store"


async def test_signup_rejects_duplicate_email(client: httpx.AsyncClient) -> None:
    await signup(client)
    response = await client.post(
        "/auth/signup",
        json={
            "full_name": "Someone",
            "email": "ZAHRAA@mail.aub.edu",
            "password": PASSWORD,
            "accept_terms": True,
        },
    )
    assert response.status_code == 409
    assert response.json()["code"] == "email_taken"


@pytest.mark.parametrize(
    ("password", "reason"),
    [("short1", "too short"), ("onlyletters", "no digit"), ("12345678", "no letter")],
)
async def test_signup_password_policy(
    client: httpx.AsyncClient, password: str, reason: str
) -> None:
    response = await client.post(
        "/auth/signup",
        json={"full_name": "A", "email": "a@b.edu", "password": password, "accept_terms": True},
    )
    assert response.status_code == 422, reason
    body = response.json()
    assert body["code"] == "validation_error"
    assert response.headers["content-type"].startswith("application/problem+json")
    # The submitted password is never echoed back.
    assert password not in response.text


async def test_signup_requires_terms_and_rejects_unknown_fields(client: httpx.AsyncClient) -> None:
    base = {"full_name": "A", "email": "a@b.edu", "password": PASSWORD}
    assert (
        await client.post("/auth/signup", json={**base, "accept_terms": False})
    ).status_code == 422
    response = await client.post(
        "/auth/signup", json={**base, "accept_terms": True, "role": "admin"}
    )
    assert response.status_code == 422


async def test_signup_rejects_control_characters_in_name(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/auth/signup",
        json={
            "full_name": "Bad\x00Name",
            "email": "a@b.edu",
            "password": PASSWORD,
            "accept_terms": True,
        },
    )
    assert response.status_code == 422


async def test_login_success_and_uniform_failures(client: httpx.AsyncClient) -> None:
    await signup(client)
    ok = await client.post(
        "/auth/login", json={"email": "zahraa@mail.aub.edu", "password": PASSWORD}
    )
    assert ok.status_code == 200
    wrong = await client.post(
        "/auth/login", json={"email": "zahraa@mail.aub.edu", "password": "nope12345"}
    )
    unknown = await client.post(
        "/auth/login", json={"email": "ghost@mail.aub.edu", "password": PASSWORD}
    )
    assert wrong.status_code == unknown.status_code == 401
    # Same message either way, so the response does not reveal which emails exist.
    assert wrong.json()["detail"] == unknown.json()["detail"]
    assert wrong.json()["code"] == unknown.json()["code"] == "invalid_credentials"


async def test_me_requires_a_valid_token(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    assert (await client.get("/me", headers=auth)).status_code == 200
    missing = await client.get("/me")
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"
    garbage = await client.get("/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert garbage.json()["code"] == "invalid_token"


async def test_tokens_signed_with_other_keys_or_alg_none_are_rejected(
    client: httpx.AsyncClient, auth: dict[str, str], settings: Settings
) -> None:
    claims = jwt.decode(auth["Authorization"].split()[1], options={"verify_signature": False})
    forged = jwt.encode(claims, "x" * 64, algorithm="HS256")
    unsigned = jwt.encode(claims, key=None, algorithm="none")  # type: ignore[arg-type]
    for token in (forged, unsigned):
        response = await client.get("/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401


async def test_expired_token_is_rejected(
    client: httpx.AsyncClient, auth: dict[str, str], settings: Settings
) -> None:
    claims = jwt.decode(auth["Authorization"].split()[1], options={"verify_signature": False})
    past = datetime.now(UTC) - timedelta(hours=1)
    claims |= {
        "iat": past - timedelta(minutes=15),
        "nbf": past - timedelta(minutes=15),
        "exp": past,
    }
    token = jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm="HS256")
    response = await client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert response.json()["code"] == "token_expired"


async def test_refresh_rotates_and_detects_reuse(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await signup(client)
    first_cookie = client.cookies.get("ss_refresh")
    assert first_cookie

    rotated = await client.post("/auth/refresh", headers=CSRF)
    assert rotated.status_code == 200
    second_cookie = client.cookies.get("ss_refresh")
    assert second_cookie
    assert second_cookie != first_cookie

    # Replaying the first cookie after the grace window looks like theft.
    client.cookies.clear()
    client.cookies.set("ss_refresh", first_cookie)
    monkeypatch.setattr("app.services.auth_service.ROTATION_GRACE", timedelta(0))
    stolen = await client.post("/auth/refresh", headers=CSRF)
    assert stolen.status_code == 401
    assert stolen.json()["code"] == "session_revoked"

    # The whole family is revoked, including the latest token.
    client.cookies.clear()
    client.cookies.set("ss_refresh", second_cookie)
    latest = await client.post("/auth/refresh", headers=CSRF)
    assert latest.status_code == 401


async def test_concurrent_refresh_inside_grace_window_does_not_revoke(
    client: httpx.AsyncClient,
) -> None:
    await signup(client)
    first_cookie = client.cookies.get("ss_refresh")
    assert (await client.post("/auth/refresh", headers=CSRF)).status_code == 200
    second_cookie = client.cookies.get("ss_refresh")
    client.cookies.clear()
    client.cookies.set("ss_refresh", first_cookie or "")
    late = await client.post("/auth/refresh", headers=CSRF)
    assert late.json()["code"] == "session_rotated"
    client.cookies.clear()
    client.cookies.set("ss_refresh", second_cookie or "")
    still_ok = await client.post("/auth/refresh", headers=CSRF)
    assert still_ok.status_code == 200


async def test_refresh_requires_csrf_header_and_origin(client: httpx.AsyncClient) -> None:
    await signup(client)
    assert (await client.post("/auth/refresh")).json()["code"] == "csrf_failed"
    evil = await client.post("/auth/refresh", headers={**CSRF, "Origin": "https://evil.example"})
    assert evil.status_code == 403


async def test_refresh_without_cookie(client: httpx.AsyncClient) -> None:
    response = await client.post("/auth/refresh", headers=CSRF)
    assert response.status_code == 401
    assert response.json()["code"] == "no_session"


async def test_logout_revokes_session_and_clears_cookie(client: httpx.AsyncClient) -> None:
    await signup(client)
    cookie = client.cookies.get("ss_refresh")
    response = await client.post("/auth/logout", headers=CSRF)
    assert response.status_code == 204
    assert (
        'ss_refresh=""' in response.headers["set-cookie"]
        or "Max-Age=0" in response.headers["set-cookie"]
    )
    client.cookies.clear()
    client.cookies.set("ss_refresh", cookie or "")
    again = await client.post("/auth/refresh", headers=CSRF)
    assert again.status_code == 401


async def test_forgot_password_does_not_reveal_accounts(
    client: httpx.AsyncClient, mailer: MemoryMailer
) -> None:
    await signup(client)
    known = await client.post("/auth/forgot-password", json={"email": "zahraa@mail.aub.edu"})
    unknown = await client.post("/auth/forgot-password", json={"email": "ghost@mail.aub.edu"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert len(mailer.outbox) == 1
    assert "#token=" in mailer.outbox[0].body  # fragment, never sent to a server


def _token_from(mailer: MemoryMailer) -> str:
    return mailer.outbox[-1].body.split("#token=")[1].split()[0]


async def test_reset_password_flow(client: httpx.AsyncClient, mailer: MemoryMailer) -> None:
    old = await signup(client)
    await client.post("/auth/forgot-password", json={"email": "zahraa@mail.aub.edu"})
    token = _token_from(mailer)

    reused = await client.post(
        "/auth/reset-password", json={"token": token, "new_password": PASSWORD}
    )
    assert reused.json()["code"] == "password_reused"

    done = await client.post(
        "/auth/reset-password", json={"token": token, "new_password": "brandnew2026"}
    )
    assert done.status_code == 200

    # Single use.
    again = await client.post(
        "/auth/reset-password", json={"token": token, "new_password": "another2026"}
    )
    assert again.json()["code"] == "invalid_reset_token"

    # Old access tokens and the old password stop working.
    assert (await client.get("/me", headers=bearer(old))).json()["code"] == "token_revoked"
    old_login = await client.post(
        "/auth/login", json={"email": "zahraa@mail.aub.edu", "password": PASSWORD}
    )
    assert old_login.status_code == 401


async def test_new_reset_link_invalidates_older_one(
    client: httpx.AsyncClient, mailer: MemoryMailer
) -> None:
    await signup(client)
    await client.post("/auth/forgot-password", json={"email": "zahraa@mail.aub.edu"})
    first = _token_from(mailer)
    await client.post("/auth/forgot-password", json={"email": "zahraa@mail.aub.edu"})
    response = await client.post(
        "/auth/reset-password", json={"token": first, "new_password": "brandnew2026"}
    )
    assert response.json()["code"] == "invalid_reset_token"


async def test_login_is_rate_limited(client: httpx.AsyncClient) -> None:
    payload = {"email": "ghost@mail.aub.edu", "password": "whatever1"}
    codes = [(await client.post("/auth/login", json=payload)).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


async def test_change_password_requires_current(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    wrong = await client.post(
        "/me/password",
        json={"current_password": "nope", "new_password": "brandnew2026"},
        headers=auth,
    )
    assert wrong.json()["code"] == "wrong_password"
    ok = await client.post(
        "/me/password",
        json={"current_password": PASSWORD, "new_password": "brandnew2026"},
        headers=auth,
    )
    assert ok.status_code == 204
    assert (await client.get("/me", headers=auth)).status_code == 401


async def test_update_profile_and_theme(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    response = await client.patch(
        "/me", json={"full_name": " Zahraa S ", "theme": "dark"}, headers=auth
    )
    assert response.json()["full_name"] == "Zahraa S"
    assert response.json()["theme"] == "dark"
    # Role can not be changed by the user.
    assert (await client.patch("/me", json={"role": "admin"}, headers=auth)).status_code == 422
