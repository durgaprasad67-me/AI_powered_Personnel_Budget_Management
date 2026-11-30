from pathlib import Path

import pytest
from app.core.config import Settings
from pydantic import ValidationError

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = BACKEND_DIR.parent


def test_requirements_file_has_pinned_dependencies():
    req_path = BACKEND_DIR / "requirements.txt"
    with open(req_path, "r", encoding="utf-8") as f:
        content = f.read()

    assert "argon2-cffi==" in content, "argon2-cffi is not pinned in requirements.txt"
    assert "PyJWT==" in content, "PyJWT is not pinned in requirements.txt"
    assert "slowapi==" in content, "slowapi is not pinned in requirements.txt"


def test_settings_refuses_to_start_when_jwt_secret_missing(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "")
    with pytest.raises(ValidationError) as exc_info:
        Settings(jwt_secret="")
    assert "JWT_SECRET is missing or under 32 characters" in str(exc_info.value)


def test_settings_refuses_to_start_when_jwt_secret_under_32_chars(monkeypatch):
    short_secret = "short_secret_under_32_chars"
    monkeypatch.setenv("JWT_SECRET", short_secret)
    with pytest.raises(ValidationError) as exc_info:
        Settings(jwt_secret=short_secret)
    assert "under 32 characters" in str(exc_info.value)


def test_settings_loads_valid_auth_configuration():
    valid_secret = "a_very_secure_secret_key_exceeding_32_characters_2026"
    settings = Settings(
        jwt_secret=valid_secret,
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
        remember_me_days=30,
        cookie_secure=False,
        allowed_origins=["http://localhost:8000", "http://localhost:3000"],
    )
    assert settings.jwt_secret == valid_secret
    assert settings.jwt_algorithm == "HS256"
    assert settings.access_token_expire_minutes == 15
    assert settings.refresh_token_expire_days == 7
    assert settings.remember_me_days == 30
    assert settings.cookie_secure is False
    assert "http://localhost:8000" in settings.allowed_origins


def test_env_example_and_gitignore():
    env_example_path = BACKEND_DIR / ".env.example"
    with open(env_example_path, "r", encoding="utf-8") as f:
        example_content = f.read()
    assert "JWT_SECRET=" in example_content
    assert "JWT_ALGORITHM=" in example_content
    assert "ACCESS_TOKEN_EXPIRE_MINUTES=" in example_content
    assert "REFRESH_TOKEN_EXPIRE_DAYS=" in example_content
    assert "REMEMBER_ME_DAYS=" in example_content
    assert "COOKIE_SECURE=" in example_content
    assert "ALLOWED_ORIGINS=" in example_content

    # Verify .env is in .gitignore
    gitignore_path = (
        (REPO_ROOT / ".gitignore")
        if (REPO_ROOT / ".gitignore").exists()
        else (BACKEND_DIR / ".gitignore")
    )
    with open(gitignore_path, "r", encoding="utf-8") as f:
        gitignore_content = f.read()
    assert ".env" in gitignore_content


def test_health_endpoint_returns_status_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

    api_v1_health = client.get("/api/v1/health")
    assert api_v1_health.status_code == 200
    assert api_v1_health.json() == {"status": "ok"}


def test_settings_refuses_to_start_when_jwt_secret_is_placeholder(monkeypatch):
    placeholder = (
        "change_this_to_a_secure_random_key_of_at_least_32_chars_in_production"
    )
    monkeypatch.setenv("JWT_SECRET", placeholder)
    with pytest.raises(ValidationError) as exc_info:
        Settings(jwt_secret=placeholder)
    assert "insecure placeholder" in str(exc_info.value).lower()


def test_auth_helpers_verification_matrix():
    from datetime import timedelta

    from app.core.security import create_access_token, is_authenticated, require_auth
    from fastapi import HTTPException

    class DummyRequest:
        def __init__(self, cookies=None, headers=None):
            self.cookies = cookies or {}
            self.headers = headers or {}
            self.state = type("State", (), {})()

    # 1. Valid token
    valid_token = create_access_token(
        user_id="user_123",
        session_id="session_abc",
        expires_delta=timedelta(minutes=15),
        username="alice",
    )
    req_valid = DummyRequest(cookies={"access_token": valid_token})
    assert is_authenticated(req_valid) is True
    assert require_auth(req_valid) == "alice"

    # 2. Expired token
    expired_token = create_access_token(
        user_id="user_123",
        session_id="session_abc",
        expires_delta=timedelta(minutes=-10),
        username="alice",
    )
    req_expired = DummyRequest(cookies={"access_token": expired_token})
    assert is_authenticated(req_expired) is False
    with pytest.raises(HTTPException) as exc_expired:
        require_auth(req_expired)
    assert exc_expired.value.status_code == 401
    assert exc_expired.value.detail == "Session expired or invalid"

    # 3. Tampered token
    tampered_token = valid_token[:-5] + "XXXXX"
    req_tampered = DummyRequest(cookies={"access_token": tampered_token})
    assert is_authenticated(req_tampered) is False
    with pytest.raises(HTTPException) as exc_tampered:
        require_auth(req_tampered)
    assert exc_tampered.value.status_code == 401
    assert exc_tampered.value.detail == "Session expired or invalid"

    # 4. Missing token
    req_missing = DummyRequest(cookies={})
    assert is_authenticated(req_missing) is False
    with pytest.raises(HTTPException) as exc_missing:
        require_auth(req_missing)
    assert exc_missing.value.status_code == 401
    assert exc_missing.value.detail == "Session expired or invalid"


def test_cookie_attributes_on_set_and_clear(monkeypatch):
    from app.api.v1.endpoints.auth import _set_auth_cookies, clear_auth_cookies
    from app.core.config import get_settings
    from fastapi import Response

    # 1. Test in dev mode (secure=False unless explicit)
    res_dev = Response()
    _set_auth_cookies(
        response=res_dev,
        access_token="test_access_token",
        refresh_token="test_refresh_token",
        csrf_token="test_csrf_token",
        remember_me=False,
    )
    raw_cookies_dev = [
        v.decode("latin-1")
        for k, v in res_dev.raw_headers
        if k.lower() == b"set-cookie"
    ]
    access_cookie_dev = next(
        c for c in raw_cookies_dev if c.startswith("access_token=")
    )
    assert "httponly" in access_cookie_dev.lower()
    assert "samesite=lax" in access_cookie_dev.lower()
    assert "path=/" in access_cookie_dev.lower()
    assert (
        "max-age=900" in access_cookie_dev.lower()
        or f"max-age={get_settings().access_token_expire_minutes * 60}"
        in access_cookie_dev.lower()
    )
    assert "secure" not in access_cookie_dev.lower()

    # 2. Test in production mode (secure=True)
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    try:
        res_prod = Response()
        _set_auth_cookies(
            response=res_prod,
            access_token="test_access_token",
            refresh_token="test_refresh_token",
            csrf_token="test_csrf_token",
            remember_me=False,
        )
        raw_cookies_prod = [
            v.decode("latin-1")
            for k, v in res_prod.raw_headers
            if k.lower() == b"set-cookie"
        ]
        access_cookie_prod = next(
            c for c in raw_cookies_prod if c.startswith("access_token=")
        )
        assert "httponly" in access_cookie_prod.lower()
        assert "samesite=lax" in access_cookie_prod.lower()
        assert "path=/" in access_cookie_prod.lower()
        assert "secure" in access_cookie_prod.lower()

        # 3. Test clear_auth_cookies uses matching path/samesite/secure
        res_clear = Response()
        clear_auth_cookies(res_clear)
        raw_cookies_clear = [
            v.decode("latin-1")
            for k, v in res_clear.raw_headers
            if k.lower() == b"set-cookie"
        ]
        access_clear = next(
            c for c in raw_cookies_clear if c.startswith("access_token=")
        )
        assert "path=/" in access_clear.lower()
        assert "samesite=lax" in access_clear.lower()
        assert "secure" in access_clear.lower()
        assert "httponly" in access_clear.lower()
        assert (
            "max-age=0" in access_clear.lower()
            or 'access_token=""' in access_clear.lower()
        )
    finally:
        monkeypatch.setenv("ENV", "dev")
        monkeypatch.setenv("ENVIRONMENT", "dev")
        get_settings.cache_clear()


def test_logout_endpoints_redirect_and_clear_cookies(client):
    # GET /logout
    res_get_logout = client.get("/logout", follow_redirects=False)
    assert res_get_logout.status_code == 303
    assert res_get_logout.headers["location"] == "/"
    cookies_get = " ".join(res_get_logout.headers.get_list("set-cookie"))
    assert "access_token" in cookies_get
    assert "refresh_token" in cookies_get
    assert "csrf_token" in cookies_get

    # GET /api/auth/logout
    res_get_api_logout = client.get("/api/auth/logout", follow_redirects=False)
    assert res_get_api_logout.status_code == 303
    assert res_get_api_logout.headers["location"] == "/"

    # POST /logout
    res_post_logout = client.post("/logout", follow_redirects=False)
    assert res_post_logout.status_code == 303
    assert res_post_logout.headers["location"] == "/"
