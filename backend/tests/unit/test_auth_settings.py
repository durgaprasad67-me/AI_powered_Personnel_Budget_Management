import os
import subprocess
import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_requirements_file_has_pinned_dependencies():
    with open("backend/requirements.txt", "r") as f:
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
    with open("backend/.env.example", "r") as f:
        example_content = f.read()
    assert "JWT_SECRET=" in example_content
    assert "JWT_ALGORITHM=" in example_content
    assert "ACCESS_TOKEN_EXPIRE_MINUTES=" in example_content
    assert "REFRESH_TOKEN_EXPIRE_DAYS=" in example_content
    assert "REMEMBER_ME_DAYS=" in example_content
    assert "COOKIE_SECURE=" in example_content
    assert "ALLOWED_ORIGINS=" in example_content

    # Verify .env is in .gitignore
    with open(".gitignore", "r") as f:
        gitignore_content = f.read()
    assert ".env" in gitignore_content


def test_health_endpoint_returns_status_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

    api_v1_health = client.get("/api/v1/health")
    assert api_v1_health.status_code == 200
    assert api_v1_health.json() == {"status": "ok"}
