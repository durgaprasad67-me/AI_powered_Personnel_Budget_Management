import asyncio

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
    return FakeUserRepository()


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
    user = asyncio.run(
        fake_user_repo.create(
            {
                "username": "reset_tester",
                "email": "reset_tester@example.com",
                "password_hash": hash_password("Valid#OldPass123!"),
            }
        )
    )
    return user


def test_reset_password_user_not_found_404(client):
    res = client.post(
        "/api/auth/reset-password",
        json={
            "identifier": "nonexistent@example.com",
            "new_password": "New#ValidPass2026!",
            "confirm_password": "New#ValidPass2026!",
        },
    )
    assert res.status_code == 404
    data = res.json()
    assert data["success"] is False
    assert data["error"]["code"] == "USER_NOT_FOUND"


def test_reset_password_weak_password_422(client, registered_user):
    res = client.post(
        "/api/auth/reset-password",
        json={
            "identifier": registered_user["username"],
            "new_password": "weak",
            "confirm_password": "weak",
        },
    )
    assert res.status_code == 422


def test_reset_password_mismatched_password_422(client, registered_user):
    res = client.post(
        "/api/auth/reset-password",
        json={
            "identifier": registered_user["email"],
            "new_password": "New#ValidPass2026!",
            "confirm_password": "Different#Pass999!",
        },
    )
    assert res.status_code == 422


def test_reset_password_success_and_login_with_new_password(
    client, fake_user_repo, registered_user
):
    # 1. Reset password by username
    res = client.post(
        "/api/auth/reset-password",
        json={
            "identifier": registered_user["username"],
            "new_password": "BrandNew#Secure2026!",
            "confirm_password": "BrandNew#Secure2026!",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert "Password reset successfully" in data["message"]

    # 2. Old password should now fail
    res_old = client.post(
        "/api/auth/login",
        json={
            "identifier": registered_user["username"],
            "password": "Valid#OldPass123!",
        },
    )
    assert res_old.status_code == 401

    # 3. New password should succeed
    res_new = client.post(
        "/api/auth/login",
        json={
            "identifier": registered_user["username"],
            "password": "BrandNew#Secure2026!",
        },
    )
    assert res_new.status_code == 200
    new_data = res_new.json()
    assert new_data["success"] is True
    assert new_data["user"]["username"] == registered_user["username"]


def test_forgot_password_alias_route(client, fake_user_repo, registered_user):
    # Test reset by email via alias route /api/auth/forgot-password
    res = client.post(
        "/api/auth/forgot-password",
        json={
            "identifier": registered_user["email"],
            "new_password": "Another#ValidPass2026!",
            "confirm_password": "Another#ValidPass2026!",
        },
    )
    assert res.status_code == 200
    assert res.json()["success"] is True
