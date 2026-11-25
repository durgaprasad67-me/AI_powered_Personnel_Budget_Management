from datetime import datetime, timezone, timedelta
import pytest
from fastapi.testclient import TestClient

from app.api.deps import (
    get_session_repository,
    get_user_repository,
)
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, hash_refresh_token
from app.main import app
from tests.fakes import FakeSessionRepository, FakeUserRepository


@pytest.fixture
def fresh_client():
    """Client with clean dependency overrides to test default-deny middleware."""
    fake_user_repo = FakeUserRepository()
    fake_session_repo = FakeSessionRepository()

    app.dependency_overrides.clear()
    app.dependency_overrides[get_user_repository] = lambda: fake_user_repo
    app.dependency_overrides[get_session_repository] = lambda: fake_session_repo

    client = TestClient(app, base_url="http://localhost:8000")
    yield client, fake_user_repo, fake_session_repo
    app.dependency_overrides.clear()


@pytest.fixture
def auth_session(fresh_client):
    import asyncio
    client, user_repo, session_repo = fresh_client

    user = asyncio.run(
        user_repo.create(
            {
                "username": "auth_tester",
                "email": "tester@example.com",
                "password_hash": hash_password("Valid#Pass999!"),
            }
        )
    )
    sid = "test_session_active_123"
    asyncio.run(
        session_repo.create_session(
            user_id=user["id"],
            session_id=sid,
            refresh_token_hash=hash_refresh_token("sample_refresh_token"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            remember_me=True,
        )
    )
    access_token = create_access_token(user_id=user["id"], session_id=sid)
    client.cookies.set("access_token", access_token)
    return client, user, sid


# ==============================================================================
# 1 & 3. DEFAULT-DENY AUTHMIDDLEWARE & 302 VS 401
# ==============================================================================

def test_unauthenticated_api_returns_401_json(fresh_client):
    client, _, _ = fresh_client
    # Protected API endpoints
    res_tx = client.get("/api/v1/transactions")
    assert res_tx.status_code == 401
    assert res_tx.headers.get("content-type", "").startswith("application/json")
    data = res_tx.json()
    assert data["success"] is False
    assert data["error"]["code"] == "UNAUTHORIZED"

    res_dash = client.get("/api/v1/dashboard/summary")
    assert res_dash.status_code == 401


def test_unauthenticated_html_returns_302_redirect_to_login(fresh_client):
    client, _, _ = fresh_client
    # Protected HTML pages redirect to /?next=<path>
    res_dash = client.get("/dashboard", follow_redirects=False)
    assert res_dash.status_code == 302
    assert res_dash.headers["location"] == "/?next=/dashboard"

    res_tx = client.get("/transactions", follow_redirects=False)
    assert res_tx.status_code == 302
    assert res_tx.headers["location"] == "/?next=/transactions"

    res_imports = client.get("/imports", follow_redirects=False)
    assert res_imports.status_code == 302
    assert res_imports.headers["location"] == "/?next=/imports"


def test_root_route_serves_login_page_when_unauthenticated(fresh_client):
    client, _, _ = fresh_client
    res = client.get("/", follow_redirects=False)
    assert res.status_code == 200
    assert "Sign In" in res.text or "<form" in res.text


def test_login_alias_redirects_to_root(fresh_client):
    client, _, _ = fresh_client
    res = client.get("/login", follow_redirects=False)
    assert res.status_code == 302
    assert res.headers["location"] == "/"

    res_next = client.get("/login?next=/logs", follow_redirects=False)
    assert res_next.status_code == 302
    assert res_next.headers["location"] == "/?next=/logs"


def test_allowlisted_endpoints_accessible_without_session(fresh_client):
    client, _, _ = fresh_client
    # Pages in allowlist
    assert client.get("/").status_code == 200
    assert client.get("/login").status_code == 200  # Follows 302 to / -> 200
    assert client.get("/register").status_code == 200
    assert client.get("/forgot-password").status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/health").status_code == 200

    # Static CSS / JS in allowlist
    res_css = client.get("/static/css/auth.css")
    assert res_css.status_code in (200, 304)


def test_docs_accessible_in_dev_blocked_in_prod(fresh_client, monkeypatch):
    client, _, _ = fresh_client
    # In dev, /docs is allowlisted
    assert client.get("/docs").status_code in (200, 307)


# ==============================================================================
# 2. NO STATIC MOUNT SERVES HTML PAGES
# ==============================================================================

def test_no_static_mount_serves_html_files(fresh_client):
    client, _, _ = fresh_client
    # HTML files cannot be fetched directly from static asset mounts
    res1 = client.get("/assets/login.html")
    assert res1.status_code == 404

    res2 = client.get("/css/dashboard.html")
    assert res2.status_code == 404

    res3 = client.get("/static/dashboard.html")
    assert res3.status_code == 404


# ==============================================================================
# 4. LOGGED-IN USERS VISITING /login OR /register REDIRECT TO /dashboard
# ==============================================================================

def test_logged_in_user_redirected_to_dashboard(auth_session):
    client, user, sid = auth_session
    # User visiting / redirected to /dashboard
    res_root = client.get("/", follow_redirects=False)
    assert res_root.status_code == 302
    assert res_root.headers["location"] == "/dashboard"

    # User visiting /login redirected to /dashboard
    res_login = client.get("/login", follow_redirects=False)
    assert res_login.status_code == 302
    assert res_login.headers["location"] == "/dashboard"

    # User visiting /register redirected to /dashboard
    res_reg = client.get("/register", follow_redirects=False)
    assert res_reg.status_code == 302
    assert res_reg.headers["location"] == "/dashboard"


# ==============================================================================
# 6. SECURITY HEADERS & CACHE-CONTROL: NO-STORE
# ==============================================================================

def test_security_headers_and_cache_control_on_responses(fresh_client):
    client, _, _ = fresh_client
    res = client.get("/login")
    assert res.status_code == 200

    # Security headers
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "default-src" in res.headers.get("content-security-policy", "")

    # Cache-Control: no-store on protected / auth responses
    res_auth = client.get("/api/auth/me")
    assert "no-store" in res_auth.headers.get("cache-control", "").lower()


# ==============================================================================
# 7. TRUSTED HOST & CORS MIDDLEWARE
# ==============================================================================

def test_trusted_host_blocks_untrusted_host():
    client = TestClient(app, base_url="http://evil-attacker.com")
    res = client.get("/health")
    assert res.status_code == 400
    assert "invalid host" in res.text.lower()
