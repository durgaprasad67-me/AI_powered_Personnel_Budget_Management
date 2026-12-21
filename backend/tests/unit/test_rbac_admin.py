import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from app.api.deps import (
    get_database,
    get_session_repository,
    get_user_repository,
)
from app.core.security import create_access_token, hash_password, hash_refresh_token
from app.main import app
from fastapi.testclient import TestClient
from tests.fakes import FakeSessionRepository, FakeUserRepository


class _FakeCollection:
    def __init__(self, count: int = 0):
        self._count = count

    async def count_documents(self, query):
        return self._count

    async def find_one(self, query, sort=None):
        return None


class _FakeDatabase:
    def __init__(self, counts: dict[str, int] | None = None):
        self._counts = counts or {}

    def __getitem__(self, name: str):
        return _FakeCollection(self._counts.get(name, 0))


@pytest.fixture
def rbac_env():
    user_repo = FakeUserRepository()
    session_repo = FakeSessionRepository()
    fake_db = _FakeDatabase(
        {
            "transactions": 42,
            "budgets": 7,
            "financial_goals": 3,
            "imports": 5,
            "rag_documents": 2,
        }
    )

    admin = asyncio.run(
        user_repo.create(
            {
                "username": "platform_boss",
                "email": "boss@example.com",
                "password_hash": hash_password("Admin#Pass99!"),
                "role": "admin",
            }
        )
    )
    regular = asyncio.run(
        user_repo.create(
            {
                "username": "normal_user",
                "email": "user@example.com",
                "password_hash": hash_password("User#Pass99!"),
                "role": "user",
            }
        )
    )

    admin_sid = "sid_admin_1"
    user_sid = "sid_user_1"
    expires = datetime.now(timezone.utc) + timedelta(days=7)

    asyncio.run(
        session_repo.create_session(
            user_id=admin["id"],
            session_id=admin_sid,
            refresh_token_hash=hash_refresh_token("refresh_admin_1"),
            expires_at=expires,
        )
    )
    asyncio.run(
        session_repo.create_session(
            user_id=regular["id"],
            session_id=user_sid,
            refresh_token_hash=hash_refresh_token("refresh_user_1"),
            expires_at=expires,
        )
    )

    app.dependency_overrides.clear()
    app.dependency_overrides[get_user_repository] = lambda: user_repo
    app.dependency_overrides[get_session_repository] = lambda: session_repo
    app.dependency_overrides[get_database] = lambda: fake_db

    client = TestClient(app, base_url="http://localhost:8000")
    admin_token = create_access_token(
        user_id=admin["id"], session_id=admin_sid, role="admin"
    )
    user_token = create_access_token(
        user_id=regular["id"], session_id=user_sid, role="user"
    )

    yield {
        "client": client,
        "user_repo": user_repo,
        "session_repo": session_repo,
        "admin": admin,
        "user": regular,
        "admin_token": admin_token,
        "user_token": user_token,
        "admin_sid": admin_sid,
        "user_sid": user_sid,
    }
    app.dependency_overrides.clear()


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_unauthenticated_admin_routes_denied(rbac_env):
    client = rbac_env["client"]
    assert client.get("/api/v1/admin/stats").status_code == 401
    assert client.get("/api/v1/admin/users").status_code == 401
    assert client.post("/api/v1/admin/cache/clear").status_code == 401

    page_res = client.get("/admin", follow_redirects=False)
    assert page_res.status_code == 303
    assert page_res.headers["location"] == "/login?next=/admin"


def test_regular_user_forbidden_on_admin_api_and_page(rbac_env):
    client = rbac_env["client"]
    headers = _auth_headers(rbac_env["user_token"])
    target_id = rbac_env["user"]["id"]

    assert client.get("/api/v1/admin/stats", headers=headers).status_code == 403
    assert client.post("/api/v1/admin/cache/clear", headers=headers).status_code == 403
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/admin/users/{target_id}/role",
            headers=headers,
            json={"role": "admin"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/admin/users/{target_id}/status",
            headers=headers,
            json={"is_active": False},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/admin/users/{target_id}/logout",
            headers=headers,
        ).status_code
        == 403
    )

    # Non-HTML request to /admin gets 403 JSON
    res_api = client.get(
        "/admin",
        headers={**headers, "Accept": "application/json"},
        follow_redirects=False,
    )
    assert res_api.status_code == 403

    # Browser HTML request to /admin redirects to /dashboard
    res_html = client.get(
        "/admin",
        headers={**headers, "Accept": "text/html"},
        follow_redirects=False,
    )
    assert res_html.status_code == 303
    assert res_html.headers["location"] == "/dashboard"


def test_register_ignores_role_and_always_assigns_user(rbac_env):
    client = rbac_env["client"]
    res = client.post(
        "/api/auth/register",
        json={
            "username": "sneaky_user",
            "email": "sneaky@example.com",
            "password": "Strong#Pass99!",
            "confirm_password": "Strong#Pass99!",
            "role": "admin",
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["user"]["role"] == "user"


def test_admin_can_reset_password_is_blocked_for_self_service(rbac_env):
    client = rbac_env["client"]
    res = client.post(
        "/api/auth/reset-password",
        json={
            "identifier": "boss@example.com",
            "new_password": "NewStrong#Pass99!",
            "confirm_password": "NewStrong#Pass99!",
        },
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"


def test_auth_me_returns_role(rbac_env):
    client = rbac_env["client"]
    res_admin = client.get(
        "/api/auth/me", headers=_auth_headers(rbac_env["admin_token"])
    )
    assert res_admin.status_code == 200
    assert res_admin.json()["user"]["role"] == "admin"

    res_user = client.get("/api/auth/me", headers=_auth_headers(rbac_env["user_token"]))
    assert res_user.status_code == 200
    assert res_user.json()["user"]["role"] == "user"


def test_admin_stats_cache_and_page_access(rbac_env):
    client = rbac_env["client"]
    headers = _auth_headers(rbac_env["admin_token"])

    page_res = client.get("/admin", headers={**headers, "Accept": "text/html"})
    assert page_res.status_code == 200
    assert "System Overview" in page_res.text

    stats_res = client.get("/api/v1/admin/stats", headers=headers)
    assert stats_res.status_code == 200
    stats = stats_res.json()["stats"]
    assert stats["total_users"] == 2
    assert stats["active_users"] == 2
    assert stats["admin_count"] == 1
    assert stats["regular_user_count"] == 1
    assert stats["active_sessions"] == 2
    assert stats["total_transactions"] == 42
    assert stats["total_budgets"] == 7
    assert stats["total_goals"] == 3
    assert stats["total_imports"] == 5
    assert stats["total_rag_documents"] == 2
    assert "cache" in stats

    clear_res = client.post("/api/v1/admin/cache/clear", headers=headers)
    assert clear_res.status_code == 200
    assert clear_res.json()["success"] is True


def test_admin_user_management_and_safety_guards(rbac_env):
    client = rbac_env["client"]
    admin_headers = _auth_headers(rbac_env["admin_token"])
    user_id = rbac_env["user"]["id"]
    admin_id = rbac_env["admin"]["id"]

    # List users hides password_hash and includes session counts
    list_res = client.get("/api/v1/admin/users", headers=admin_headers)
    assert list_res.status_code == 200
    users = list_res.json()["users"]
    assert len(users) == 2
    for u in users:
        assert "password_hash" not in u
        assert u["active_sessions"] == 1

    # Filter by role
    only_admins = client.get("/api/v1/admin/users?role=admin", headers=admin_headers)
    assert only_admins.status_code == 200
    assert only_admins.json()["total"] == 1

    # Self-demotion & self-deactivation blocked
    assert (
        client.patch(
            f"/api/v1/admin/users/{admin_id}/role",
            headers=admin_headers,
            json={"role": "user"},
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"/api/v1/admin/users/{admin_id}/status",
            headers=admin_headers,
            json={"is_active": False},
        ).status_code
        == 400
    )

    # Promote regular user -> admin, then verify immediate access
    promote_res = client.patch(
        f"/api/v1/admin/users/{user_id}/role",
        headers=admin_headers,
        json={"role": "admin"},
    )
    assert promote_res.status_code == 200
    assert promote_res.json()["user"]["role"] == "admin"

    # Even with an old JWT claiming role="user", fresh DB check grants admin access
    user_headers = _auth_headers(rbac_env["user_token"])
    assert client.get("/api/v1/admin/stats", headers=user_headers).status_code == 200

    # Demote back to user -> immediate 403
    demote_res = client.patch(
        f"/api/v1/admin/users/{user_id}/role",
        headers=admin_headers,
        json={"role": "user"},
    )
    assert demote_res.status_code == 200
    assert client.get("/api/v1/admin/stats", headers=user_headers).status_code == 403

    # Force logout revokes user session -> subsequent request returns 401
    logout_res = client.post(
        f"/api/v1/admin/users/{user_id}/logout",
        headers=admin_headers,
    )
    assert logout_res.status_code == 200
    assert logout_res.json()["revoked_sessions"] == 1
    assert client.get("/api/auth/me", headers=user_headers).status_code == 401

    # Deactivate user blocks login too
    deact_res = client.patch(
        f"/api/v1/admin/users/{user_id}/status",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert deact_res.status_code == 200
    assert deact_res.json()["user"]["is_active"] is False

    login_blocked = client.post(
        "/api/auth/login",
        json={"identifier": "user@example.com", "password": "User#Pass99!"},
    )
    assert login_blocked.status_code == 403
    assert login_blocked.json()["error"]["code"] == "USER_INACTIVE"

    # Reactivate user allows login again
    react_res = client.patch(
        f"/api/v1/admin/users/{user_id}/status",
        headers=admin_headers,
        json={"is_active": True},
    )
    assert react_res.status_code == 200
    login_ok = client.post(
        "/api/auth/login",
        json={"identifier": "user@example.com", "password": "User#Pass99!"},
    )
    assert login_ok.status_code == 200
    assert login_ok.json()["user"]["role"] == "user"


def test_global_docs_endpoint_removed(rbac_env):
    client = rbac_env["client"]
    admin_headers = _auth_headers(rbac_env["admin_token"])
    assert (
        client.get("/api/v1/admin/global-docs", headers=admin_headers).status_code
        == 404
    )
    stats = client.get("/api/v1/admin/stats", headers=admin_headers).json()["stats"]
    assert "total_global_docs" not in stats
    assert "active_admin_count" in stats


def test_set_admin_script_exact_email_case_insensitive_no_create():
    import sys
    from pathlib import Path

    scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from set_admin import promote_to_admin

    repo = FakeUserRepository()
    existing = asyncio.run(
        repo.create(
            {
                "username": "Yuva",
                "email": "yuva@gmail.com",
                "password_hash": hash_password("Strong#Pass99!"),
                "role": "user",
            }
        )
    )

    # Non-existent email raises LookupError and creates nothing
    with pytest.raises(LookupError):
        asyncio.run(promote_to_admin("missing@gmail.com", repo))
    assert len(repo.users) == 1

    # Username (not email) is rejected
    with pytest.raises(ValueError):
        asyncio.run(promote_to_admin("Yuva", repo))
    assert repo.users[existing["id"]]["role"] == "user"

    # Mixed-case exact email promotes existing user without changing other data
    updated = asyncio.run(promote_to_admin("  YuVa@Gmail.COM ", repo))
    assert updated["id"] == existing["id"]
    assert updated["role"] == "admin"
    assert updated["username"] == "Yuva"
    assert updated["email"] == "yuva@gmail.com"
    assert len(repo.users) == 1


def test_last_admin_cannot_delete_own_account(rbac_env):
    client = rbac_env["client"]
    admin_headers = _auth_headers(rbac_env["admin_token"])

    # Only 1 active admin exists -> delete blocked with 400 LAST_ADMIN
    res = client.delete("/api/auth/me", headers=admin_headers)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "LAST_ADMIN"

    # Also blocked on alias endpoint
    res_alias = client.post("/api/auth/delete-account", headers=admin_headers)
    assert res_alias.status_code == 400
    assert res_alias.json()["error"]["code"] == "LAST_ADMIN"

    # Promote second user to admin -> now deleting first admin is allowed
    user_id = rbac_env["user"]["id"]
    promote = client.patch(
        f"/api/v1/admin/users/{user_id}/role",
        headers=admin_headers,
        json={"role": "admin"},
    )
    assert promote.status_code == 200
    res_ok = client.delete("/api/auth/me", headers=admin_headers)
    assert res_ok.status_code == 200


def test_admin_html_alias_redirects_and_status_codes(rbac_env):
    client = rbac_env["client"]
    admin_headers = _auth_headers(rbac_env["admin_token"])
    user_headers = _auth_headers(rbac_env["user_token"])

    # Logged-out visitor on /admin.html -> redirect to Sign In
    res_unauth = client.get("/admin.html", follow_redirects=False)
    assert res_unauth.status_code == 303
    assert res_unauth.headers["location"] == "/login?next=/admin.html"

    # Normal user on /admin.html -> redirected to /dashboard (HTML) or 403 (JSON)
    res_user_html = client.get(
        "/admin.html",
        headers={**user_headers, "Accept": "text/html"},
        follow_redirects=False,
    )
    assert res_user_html.status_code == 303
    assert res_user_html.headers["location"] == "/dashboard"

    res_user_json = client.get(
        "/admin.html",
        headers={**user_headers, "Accept": "application/json"},
        follow_redirects=False,
    )
    assert res_user_json.status_code == 403

    # Admin on /admin.html -> redirects to /admin -> 200
    res_admin = client.get(
        "/admin.html",
        headers={**admin_headers, "Accept": "text/html"},
        follow_redirects=True,
    )
    assert res_admin.status_code == 200
    assert "System Overview" in res_admin.text
