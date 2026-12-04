from datetime import datetime, timedelta, timezone

import pytest
from app.api.deps import (
    get_session_repository,
    get_user_repository,
)
from app.core.security import hash_password
from app.main import app
from fastapi.testclient import TestClient
from tests.fakes import FakeSessionRepository, FakeUserRepository


@pytest.fixture
def fake_user_repo():
    repo = FakeUserRepository()
    return repo


@pytest.fixture
def fake_session_repo():
    return FakeSessionRepository()


@pytest.fixture
def client(fake_user_repo, fake_session_repo):
    app.dependency_overrides[get_user_repository] = lambda: fake_user_repo
    app.dependency_overrides[get_session_repository] = lambda: fake_session_repo
    client = TestClient(app)
    yield client
    app.dependency_overrides.clear()


@pytest.fixture
def registered_user(fake_user_repo):
    import asyncio

    user = asyncio.run(
        fake_user_repo.create(
            {
                "username": "charlie_test",
                "email": "charlie@example.com",
                "password_hash": hash_password("Valid#Pass2026!"),
            }
        )
    )
    return user


# ==============================================================================
# 1. LOGIN TESTS
# ==============================================================================


def test_login_user_not_found_401(client):
    res = client.post(
        "/api/auth/login",
        json={"identifier": "nonexistent@example.com", "password": "AnyPassword123!"},
    )
    assert res.status_code == 401
    data = res.json()
    assert data["success"] is False
    assert data["error"]["code"] == "USER_NOT_FOUND"
    assert (
        "We couldn't find an account with this email/username"
        in data["error"]["message"]
    )
    assert data["error"]["field"] == "identifier"


def test_login_wrong_password_countdown_and_lockout_429(client, registered_user):
    # Attempts 1 to 4 should return 401 INVALID_PASSWORD with remaining count
    for attempt in range(1, 5):
        res = client.post(
            "/api/auth/login",
            json={"identifier": "charlie@example.com", "password": "WrongPassword#999"},
        )
        assert res.status_code == 401
        data = res.json()
        assert data["success"] is False
        assert data["error"]["code"] == "INVALID_PASSWORD"
        expected_remaining = 5 - attempt
        assert f"{expected_remaining} attempt" in data["error"]["message"]

    # 5th failed attempt triggers 15-minute lockout (429 + Retry-After)
    res5 = client.post(
        "/api/auth/login",
        json={"identifier": "charlie@example.com", "password": "WrongPassword#999"},
    )
    assert res5.status_code == 429
    assert res5.headers.get("retry-after") == "900"
    data5 = res5.json()
    assert data5["success"] is False
    assert data5["error"]["code"] == "ACCOUNT_LOCKED"
    assert "locked for 15 minutes" in data5["error"]["message"].lower()

    # Subsequent attempt during lockout period still returns 429
    res_locked = client.post(
        "/api/auth/login",
        json={"identifier": "charlie@example.com", "password": "Valid#Pass2026!"},
    )
    assert res_locked.status_code == 429
    assert "retry-after" in res_locked.headers


def test_login_success_by_username_and_by_email(client, registered_user):
    # Lookup by email (contains '@')
    res_email = client.post(
        "/api/auth/login",
        json={"identifier": "CHARLIE@EXAMPLE.COM", "password": "Valid#Pass2026!"},
    )
    assert res_email.status_code == 200
    assert res_email.json()["success"] is True
    assert res_email.json()["user"]["username"] == "charlie_test"

    # Lookup by username_lower (no '@')
    res_user = client.post(
        "/api/auth/login",
        json={"identifier": "CHARLIE_TEST", "password": "Valid#Pass2026!"},
    )
    assert res_user.status_code == 200
    assert res_user.json()["success"] is True
    assert res_user.json()["user"]["email"] == "charlie@example.com"


# ==============================================================================
# 2. COOKIES & REMEMBER ME TESTS
# ==============================================================================


def test_login_cookies_session_vs_remember_me(client, registered_user):
    # 1. Unchecked remember_me => session cookies (max_age is None)
    res_session = client.post(
        "/api/auth/login",
        json={
            "identifier": "charlie_test",
            "password": "Valid#Pass2026!",
            "remember_me": False,
        },
    )
    assert res_session.status_code == 200
    cookies_header = res_session.headers.get_list("set-cookie")
    cookies_str = " ".join(cookies_header)

    assert "access_token=" in cookies_str
    assert "refresh_token=" in cookies_str
    assert "csrf_token=" in cookies_str
    assert "HttpOnly" in cookies_str
    assert "Path=/api/auth" in cookies_str  # refresh_token scoped to /api/auth

    # 2. Checked remember_me => persistent cookies (Max-Age present)
    res_remember = client.post(
        "/api/auth/login",
        json={
            "identifier": "charlie_test",
            "password": "Valid#Pass2026!",
            "remember_me": True,
        },
    )
    assert res_remember.status_code == 200
    remember_cookies = " ".join(res_remember.headers.get_list("set-cookie"))
    assert "Max-Age=" in remember_cookies


# ==============================================================================
# 3. CSRF PROTECTION TESTS
# ==============================================================================


def test_csrf_cookie_set_on_pages_and_exempt_on_login_register(client):
    # GET /login sets csrf_token cookie
    res_login_page = client.get("/login")
    assert res_login_page.status_code == 200
    assert "csrf_token=" in " ".join(res_login_page.headers.get_list("set-cookie"))

    # GET /register sets csrf_token cookie
    res_reg_page = client.get("/register")
    assert res_reg_page.status_code == 200
    assert "csrf_token=" in " ".join(res_reg_page.headers.get_list("set-cookie"))


def test_csrf_protection_blocks_mutating_requests_with_invalid_header(
    client, registered_user
):
    # Log in first to get cookies
    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "charlie_test", "password": "Valid#Pass2026!"},
    )
    assert login_res.status_code == 200

    access_tok = login_res.cookies.get("access_token")
    csrf_tok = login_res.cookies.get("csrf_token")
    assert csrf_tok is not None

    # Mutating request without X-CSRF-Token header -> 403
    client.cookies.set("csrf_token", csrf_tok)
    client.cookies.set("access_token", access_tok)
    res_blocked = client.post("/api/auth/logout")
    assert res_blocked.status_code == 403
    assert res_blocked.json()["error"]["code"] == "CSRF_ERROR"

    # Mutating request with mismatched X-CSRF-Token header -> 403
    res_mismatched = client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": "completely_wrong_token"},
    )
    assert res_mismatched.status_code == 403
    assert res_mismatched.json()["error"]["code"] == "CSRF_ERROR"

    # Mutating request with valid matching X-CSRF-Token header -> 303 redirect to /
    res_allowed = client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": csrf_tok},
        follow_redirects=False,
    )
    assert res_allowed.status_code == 303
    assert res_allowed.headers["location"] == "/"


# ==============================================================================
# 4. REFRESH, LOGOUT, & ME TESTS
# ==============================================================================


def test_refresh_token_rotation_and_replay_detection(client, registered_user):
    # 1. Login
    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "charlie_test", "password": "Valid#Pass2026!"},
    )
    assert login_res.status_code == 200
    refresh_tok_1 = login_res.cookies.get("refresh_token")
    csrf_tok_1 = login_res.cookies.get("csrf_token")

    # 2. Successful refresh with rotation
    client.cookies.set("refresh_token", refresh_tok_1)
    client.cookies.set("csrf_token", csrf_tok_1)
    refresh_res = client.post(
        "/api/auth/refresh",
        headers={"X-CSRF-Token": csrf_tok_1},
    )
    assert refresh_res.status_code == 200
    assert refresh_res.json()["success"] is True

    refresh_tok_2 = refresh_res.cookies.get("refresh_token")
    csrf_tok_2 = refresh_res.cookies.get("csrf_token")
    assert refresh_tok_2 != refresh_tok_1

    # 3. Replay attack: client attempts to use old refresh_tok_1 again
    client.cookies.set("refresh_token", refresh_tok_1)
    client.cookies.set("csrf_token", csrf_tok_2)
    replay_res = client.post(
        "/api/auth/refresh",
        headers={"X-CSRF-Token": csrf_tok_2},
    )
    assert replay_res.status_code == 401
    assert replay_res.json()["error"]["code"] == "REPLAY_DETECTED"

    # 4. Confirm the session was revoked because of replay
    client.cookies.set("refresh_token", refresh_tok_2)
    subsequent_res = client.post(
        "/api/auth/refresh",
        headers={"X-CSRF-Token": csrf_tok_2},
    )
    assert subsequent_res.status_code == 401


def test_logout_revokes_session_and_clears_cookies(client, registered_user):
    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "charlie_test", "password": "Valid#Pass2026!"},
    )
    assert login_res.status_code == 200
    csrf_tok = login_res.cookies.get("csrf_token")

    logout_res = client.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": csrf_tok},
        follow_redirects=False,
    )
    assert logout_res.status_code == 303
    assert logout_res.headers["location"] == "/"

    # Check cookies cleared
    set_cookies = " ".join(logout_res.headers.get_list("set-cookie"))
    assert 'access_token=""' in set_cookies or "access_token=;" in set_cookies
    assert 'refresh_token=""' in set_cookies or "refresh_token=;" in set_cookies
    assert 'csrf_token=""' in set_cookies or "csrf_token=;" in set_cookies


def test_get_me_returns_user_details_and_no_sensitive_fields(client, registered_user):
    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "charlie_test", "password": "Valid#Pass2026!"},
    )
    assert login_res.status_code == 200

    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    data = me_res.json()
    assert data["success"] is True
    assert data["user"]["username"] == "charlie_test"
    assert data["user"]["email"] == "charlie@example.com"
    # Verify expected fields are present
    expected_fields = {
        "username",
        "email",
        "created_at",
        "last_login_at",
        "seconds_remaining",
        "transactions_count",
        "budgets_count",
        "goals_count",
        "last_import",
    }
    assert expected_fields.issubset(set(data["user"].keys()))
    # NEVER return password hash, salt, token, or internal ids
    forbidden = {"password_hash", "salt", "token", "id", "_id"}
    assert forbidden.isdisjoint(set(data["user"].keys()))


# ==============================================================================
# 5. ACCESS TOKEN VERIFICATION CHECKS REVOKED / EXPIRED SESSION
# ==============================================================================


def test_access_token_fails_when_session_revoked(
    client, registered_user, fake_session_repo
):
    import asyncio

    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "charlie_test", "password": "Valid#Pass2026!"},
    )
    assert login_res.status_code == 200

    # Revoke all sessions in repo directly
    for s in fake_session_repo.sessions.values():
        asyncio.run(fake_session_repo.revoke_session(s["session_id"]))

    # Calling /me with active access token should now fail with 401 SESSION_REVOKED
    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 401
    assert me_res.json()["error"]["code"] == "SESSION_REVOKED"


def test_access_token_fails_when_session_expired(
    client, registered_user, fake_session_repo
):
    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "charlie_test", "password": "Valid#Pass2026!"},
    )
    assert login_res.status_code == 200

    # Expire session in repo
    for s in fake_session_repo.sessions.values():
        s["expires_at"] = datetime.now(timezone.utc) - timedelta(hours=1)

    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 401
    assert me_res.json()["error"]["code"] == "SESSION_EXPIRED"


def test_delete_account_unauthenticated_401(client):
    res = client.delete("/api/auth/me")
    assert res.status_code == 401


def test_delete_account_success_deletes_user_and_revokes_session(
    client, registered_user, fake_user_repo, fake_session_repo
):
    login_res = client.post(
        "/api/auth/login",
        json={"identifier": "charlie_test", "password": "Valid#Pass2026!"},
    )
    assert login_res.status_code == 200
    user_id = registered_user["id"]
    assert str(user_id) in fake_user_repo.users

    csrf_tok = login_res.cookies.get("csrf_token")
    headers = {"X-CSRF-Token": csrf_tok} if csrf_tok else {}

    # Delete account
    del_res = client.delete("/api/auth/me", headers=headers)
    assert del_res.status_code == 200
    del_data = del_res.json()
    assert del_data["success"] is True

    # User should be removed from repository
    assert str(user_id) not in fake_user_repo.users

    # Subsequent /me should return 401
    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 401
<<<<<<< HEAD
=======


def test_register_check_availability_pre_submit(client, registered_user):
    # Taken username and email (case-insensitive)
    taken = client.get(
        "/api/auth/register/check-availability",
        params={"username": "CHARLIE_TEST", "email": "CHARLIE@example.com"},
    )
    assert taken.status_code == 200
    data = taken.json()
    assert data["success"] is True
    assert data["username_available"] is False
    assert "already taken" in data["username_message"]
    assert data["email_available"] is False
    assert "already exists" in data["email_message"]

    # Available username and email
    free = client.get(
        "/api/auth/register/check-availability",
        params={"username": "brand_new_user", "email": "brand_new@example.com"},
    )
    assert free.status_code == 200
    free_data = free.json()
    assert free_data["username_available"] is True
    assert free_data["username_message"] is None
    assert free_data["email_available"] is True
    assert free_data["email_message"] is None
>>>>>>> dev
