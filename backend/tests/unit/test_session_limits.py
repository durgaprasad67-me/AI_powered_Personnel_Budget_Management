import asyncio
from datetime import datetime, timezone

import pytest
from app.api.deps import get_session_repository, get_user_repository
from app.core.config import get_settings
from app.core.security import hash_password
from app.db.indexes import ensure_indexes
from app.main import app
from fastapi.testclient import TestClient
from tests.fakes import FakeSessionRepository, FakeUserRepository


@pytest.fixture
def session_env():
    user_repo = FakeUserRepository()
    session_repo = FakeSessionRepository()

    user = asyncio.run(
        user_repo.create(
            {
                "username": "session_user",
                "email": "session@example.com",
                "password_hash": hash_password("Strong#Pass99!"),
                "role": "user",
            }
        )
    )

    app.dependency_overrides.clear()
    app.dependency_overrides[get_user_repository] = lambda: user_repo
    app.dependency_overrides[get_session_repository] = lambda: session_repo

    yield user, user_repo, session_repo
    app.dependency_overrides.clear()


def _new_browser() -> TestClient:
    return TestClient(app, base_url="http://localhost:8000")


def _login(
    browser: TestClient, email: str = "session@example.com", pwd: str = "Strong#Pass99!"
):
    return browser.post(
        "/api/auth/login",
        json={"identifier": email, "password": pwd, "remember_me": False},
    )


def _logout(browser: TestClient):
    csrf = browser.cookies.get("csrf_token") or ""
    return browser.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": csrf},
        follow_redirects=False,
    )


def test_same_browser_relogin_and_logout_leaves_one_then_zero(session_env):
    user, _, session_repo = session_env
    browser = _new_browser()

    # First login -> 1 active session
    assert _login(browser).status_code == 200
    active_after_first = asyncio.run(
        session_repo.get_active_sessions_for_user(user["id"])
    )
    assert len(active_after_first) == 1
    first_sid = active_after_first[0]["session_id"]

    # Already logged in GET /login redirects to /dashboard
    login_page = browser.get("/login", follow_redirects=False)
    assert login_page.status_code == 303
    assert login_page.headers["location"] == "/dashboard"

    # Re-login from SAME browser -> old session revoked, still only 1 active
    assert _login(browser).status_code == 200
    active_after_second = asyncio.run(
        session_repo.get_active_sessions_for_user(user["id"])
    )
    assert len(active_after_second) == 1
    assert active_after_second[0]["session_id"] != first_sid
    assert session_repo.sessions[first_sid]["revoked"] is True

    # Logout -> 0 active sessions
    assert _logout(browser).status_code == 303
    active_after_logout = asyncio.run(
        session_repo.get_active_sessions_for_user(user["id"])
    )
    assert len(active_after_logout) == 0


def test_relogin_with_only_refresh_cookie_still_revokes_previous_session(session_env):
    user, _, session_repo = session_env
    browser = _new_browser()

    assert _login(browser).status_code == 200
    first_sid = asyncio.run(session_repo.get_active_sessions_for_user(user["id"]))[0][
        "session_id"
    ]

    # Simulate expired/missing access_token while refresh_token cookie remains
    browser.cookies.delete("access_token", path="/")
    assert _login(browser).status_code == 200

    active = asyncio.run(session_repo.get_active_sessions_for_user(user["id"]))
    assert len(active) == 1
    assert session_repo.sessions[first_sid]["revoked"] is True


def test_four_browsers_enforces_max_three_active_sessions_revokes_oldest(session_env):
    user, _, session_repo = session_env
    assert get_settings().max_active_sessions_per_user == 3

    browsers = [_new_browser() for _ in range(4)]
    sids: list[str] = []
    for b in browsers:
        assert _login(b).status_code == 200
        active = asyncio.run(session_repo.get_active_sessions_for_user(user["id"]))
        # Track newest created sid
        newest = max(active, key=lambda s: s["created_at"])
        sids.append(newest["session_id"])

    # Only 3 remain active; the oldest (browser 0) was revoked
    active_final = asyncio.run(session_repo.get_active_sessions_for_user(user["id"]))
    assert len(active_final) == 3
    active_ids = {s["session_id"] for s in active_final}
    assert sids[0] not in active_ids
    assert session_repo.sessions[sids[0]]["revoked"] is True
    assert set(sids[1:]) == active_ids

    # Browser 0 is rejected (401), browser 3 works (200)
    assert browsers[0].get("/api/auth/me").status_code == 401
    assert browsers[3].get("/api/auth/me").status_code == 200


def test_password_reset_revokes_all_active_sessions(session_env):
    user, _, session_repo = session_env
    b1, b2 = _new_browser(), _new_browser()
    assert _login(b1).status_code == 200
    assert _login(b2).status_code == 200
    assert len(asyncio.run(session_repo.get_active_sessions_for_user(user["id"]))) == 2

    reset_res = b1.post(
        "/api/auth/reset-password",
        json={
            "identifier": "session@example.com",
            "new_password": "NewStrong#Pass99!",
            "confirm_password": "NewStrong#Pass99!",
        },
    )
    assert reset_res.status_code == 200
    assert len(asyncio.run(session_repo.get_active_sessions_for_user(user["id"]))) == 0
    assert b1.get("/api/auth/me").status_code == 401
    assert b2.get("/api/auth/me").status_code == 401


def test_sessions_ttl_index_and_date_expiry_type(session_env):
    user, _, session_repo = session_env
    browser = _new_browser()
    assert _login(browser).status_code == 200
    active = asyncio.run(session_repo.get_active_sessions_for_user(user["id"]))
    assert isinstance(active[0]["expires_at"], datetime)
    assert active[0]["expires_at"].tzinfo is not None or active[0][
        "expires_at"
    ] > datetime.now(timezone.utc)

    created_indexes: list[tuple] = []

    class _IndexColl:
        def find(self, *a, **k):
            return self

        def __aiter__(self):
            return self

        async def __anext__(self):
            raise StopAsyncIteration

        async def index_information(self):
            return {}

        async def create_index(self, keys, **kwargs):
            created_indexes.append((keys, kwargs))

    class _FakeDB:
        def __getitem__(self, name):
            return _IndexColl()

    # ensure_indexes creates TTL index on expires_at with expireAfterSeconds=0
    asyncio.run(ensure_indexes(_FakeDB()))
    ttl_matches = [
        (keys, kw)
        for keys, kw in created_indexes
        if kw.get("name") == "sessions_expires_at_ttl"
    ]
    assert len(ttl_matches) == 1
    assert ttl_matches[0][0] == [("expires_at", 1)]
    assert ttl_matches[0][1].get("expireAfterSeconds") == 0
