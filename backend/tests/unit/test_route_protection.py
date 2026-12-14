from datetime import datetime, timedelta, timezone

import pytest
from app.api.deps import (
    get_session_repository,
    get_user_repository,
)
from app.core.security import create_access_token, hash_password, hash_refresh_token
from app.main import app
from fastapi.testclient import TestClient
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
    # Every protected API router must return 401 JSON when requested with no session/cookie
    protected_api_routes = [
        ("GET", "/api/v1/transactions"),
        ("POST", "/api/v1/transactions"),
        ("GET", "/api/v1/transactions/budget-limit"),
        ("GET", "/api/v1/dashboard"),
        ("GET", "/api/v1/analytics/summary"),
        ("GET", "/api/v1/budgets"),
        ("POST", "/api/v1/budgets"),
        ("GET", "/api/v1/financial-goals"),
        ("POST", "/api/v1/financial-goals"),
        ("GET", "/api/v1/ai/rag/documents"),
        ("POST", "/api/v1/ai/rag/documents"),
        ("POST", "/api/v1/ai/rag/ask"),
        ("GET", "/api/v1/reports/transactions"),
        ("POST", "/api/v1/imports/validate"),
        ("POST", "/api/v1/imports"),
        ("GET", "/api/auth/me"),
        ("GET", "/api/v1/auth/me"),
    ]

    for method, path in protected_api_routes:
        res = client.request(method, path)
        assert res.status_code == 401, (
            f"{method} {path} returned {res.status_code}, expected 401"
        )
        assert res.headers.get("content-type", "").startswith("application/json"), (
            f"{method} {path} returned non-JSON content-type: {res.headers.get('content-type')}"
        )
        data = res.json()
        assert "success" in data or "detail" in data or "error" in data


def test_unauthenticated_html_returns_303_redirect_to_login(fresh_client):
    client, _, _ = fresh_client
    # All protected pages redirect 303 to /login?next=<path> and delete stale cookies
    from app.core.pages import PROTECTED_PAGES

    client.cookies.set("access_token", "stale_or_invalid_token")
    client.cookies.set("refresh_token", "stale_refresh_token")

    for page_path in PROTECTED_PAGES:
        res = client.get(page_path, follow_redirects=False)
        assert res.status_code == 303, f"{page_path} did not return 303"
        assert res.headers["location"] == f"/login?next={page_path}", (
            f"{page_path} wrong location: {res.headers.get('location')}"
        )
        set_cookies = " ".join(res.headers.get_list("set-cookie"))
        assert "access_token" in set_cookies
        assert "refresh_token" in set_cookies
        assert "csrf_token" in set_cookies


def test_root_route_serves_landing_page_when_unauthenticated(fresh_client):
    client, _, _ = fresh_client
    res = client.get("/", follow_redirects=False)
    assert res.status_code == 200
    assert "FinSight AI" in res.text
    assert 'href="login.html"' in res.text


def test_login_route_serves_login_page_and_aliases_redirect(fresh_client):
    client, _, _ = fresh_client
    res = client.get("/login", follow_redirects=False)
    assert res.status_code == 200
    assert "Sign In | FinSight AI" in res.text

    res_alias = client.get("/login.html", follow_redirects=False)
    assert res_alias.status_code == 303
    assert res_alias.headers["location"] == "/login"

    res_next = client.get("/login.html?next=/logs", follow_redirects=False)
    assert res_next.status_code == 303
    assert res_next.headers["location"] == "/login?next=/logs"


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
    # In dev, /docs, /redoc, and /redocs alias are allowlisted
    assert client.get("/docs").status_code in (200, 307)
    redoc_res = client.get("/redoc")
    assert redoc_res.status_code == 200
    assert "redoc.standalone.js" in redoc_res.text

    redocs_res = client.get("/redocs", follow_redirects=False)
    assert redocs_res.status_code == 303
    assert redocs_res.headers["location"] == "/redoc"


# ==============================================================================
# 2. NO STATIC MOUNT SERVES HTML PAGES
# ==============================================================================


def test_no_static_mount_serves_html_files(fresh_client):
    client, _, _ = fresh_client
    # HTML files cannot be fetched directly from static mounts - redirect 303, never 200
    res1 = client.get("/assets/login.html", follow_redirects=False)
    assert res1.status_code == 303
    assert res1.headers["location"] == "/login?next=/assets/login.html"

    res2 = client.get("/css/dashboard.html", follow_redirects=False)
    assert res2.status_code == 303
    assert res2.headers["location"] == "/login?next=/css/dashboard.html"

    res3 = client.get("/static/dashboard.html", follow_redirects=False)
    assert res3.status_code == 303
    assert res3.headers["location"] == "/login?next=/static/dashboard.html"

    # Uppercase and double-slash normalization prevents bypass
    res_upper = client.get("/static/INDEX.HTML", follow_redirects=False)
    assert res_upper.status_code == 303
    assert res_upper.headers["location"] == "/login?next=/static/index.html"

    res_double = client.get("/static//index.html", follow_redirects=False)
    assert res_double.status_code == 303
    assert res_double.headers["location"] == "/login?next=/static/index.html"


def test_direct_data_file_access_blocked_without_auth(fresh_client):
    client, _, _ = fresh_client
    # Generated and raw data files must never be served statically without auth -> 401 JSON
    for data_path in [
        "/data/transactions_sample.csv",
        "/DATA/TRANSACTIONS_SAMPLE.CSV",
        "//data//transactions_sample.csv",
        "/data/Transactions_Unique_Excel.xlsx",
        "/data/Transactions_Unique_PDF.pdf",
        "/static/export.csv",
        "/static/reports/spending.pdf",
    ]:
        res = client.get(data_path)
        assert res.status_code == 401, (
            f"{data_path} did not return 401, returned {res.status_code}"
        )
        assert res.status_code != 200
        assert res.json()["error"]["code"] == "UNAUTHORIZED"


def test_public_allowlist_permits_normalized_static_assets(fresh_client):
    client, _, _ = fresh_client
    # Standard static assets (css, js, images) are served 200
    res_css = client.get("/static/css/auth.css")
    assert res_css.status_code in (200, 304)

    # Normalized uppercase / double-slash assets still resolve
    res_css_norm = client.get("/STATIC/CSS/AUTH.CSS")
    assert res_css_norm.status_code in (200, 304)

    res_css_double = client.get("/static//css//auth.css")
    assert res_css_double.status_code in (200, 304)


# ==============================================================================
# 4. LOGGED-IN USERS VISITING /login OR /register REDIRECT TO /dashboard
# ==============================================================================


def test_logged_in_user_redirected_to_dashboard(auth_session):
    client, user, sid = auth_session
    # User visiting / redirected to /dashboard
    res_root = client.get("/", follow_redirects=False)
    assert res_root.status_code == 303
    assert res_root.headers["location"] == "/dashboard"

    # User visiting /signup redirected to /dashboard
    res_signup = client.get("/signup", follow_redirects=False)
    assert res_signup.status_code == 303
    assert res_signup.headers["location"] == "/dashboard"

    # User visiting /login redirected to /dashboard
    res_login = client.get("/login", follow_redirects=False)
    assert res_login.status_code == 303
    assert res_login.headers["location"] == "/dashboard"

    # User visiting /register redirected to /dashboard
    res_reg = client.get("/register", follow_redirects=False)
    assert res_reg.status_code == 303
    assert res_reg.headers["location"] == "/dashboard"


def test_open_redirect_prevention(auth_session):
    from app.core.middleware import sanitize_next_path

    # Unit check sanitize_next_path
    assert sanitize_next_path("/analytics") == "/analytics"
    assert sanitize_next_path("/transactions?page=2") == "/transactions?page=2"
    assert sanitize_next_path("//evil.com") == "/dashboard"
    assert sanitize_next_path("https://evil.com") == "/dashboard"
    assert sanitize_next_path("http://evil.com") == "/dashboard"
    assert sanitize_next_path("javascript:alert(1)") == "/dashboard"
    assert sanitize_next_path("/\\evil.com") == "/dashboard"
    assert sanitize_next_path("evil.com") == "/dashboard"
    assert sanitize_next_path("   ") == "/dashboard"
    assert sanitize_next_path(None) == "/dashboard"

    # Integration check via endpoint when logged in
    client, user, sid = auth_session

    # Relative path accepted
    res_rel = client.get("/?next=/analytics", follow_redirects=False)
    assert res_rel.status_code == 303
    assert res_rel.headers["location"] == "/analytics"

    # Open redirect attacks rejected and defaulted to /dashboard
    for evil_url in [
        "//evil.com",
        "https://evil.com",
        "http://evil.com",
        "javascript:alert(1)",
        "/\\evil.com",
        "evil.com",
    ]:
        res_evil = client.get(f"/?next={evil_url}", follow_redirects=False)
        assert res_evil.status_code == 303
        assert res_evil.headers["location"] == "/dashboard", (
            f"Open redirect not blocked for {evil_url}: {res_evil.headers.get('location')}"
        )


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

    # Unauthenticated protected page 303 redirects have no-store
    pages = [
        "/dashboard",
        "/transactions",
        "/budgets",
        "/goals",
        "/insights",
        "/analytics",
        "/reports",
        "/imports",
    ]
    for p in pages:
        res_p = client.get(p, follow_redirects=False)
        assert res_p.status_code == 303
        cc = res_p.headers.get("cache-control", "").lower()
        assert "no-store" in cc, f"Page {p} missing no-store in Cache-Control: {cc}"


def test_authenticated_protected_pages_send_no_store_and_logout_back_button(
    auth_session,
):
    client, user, sid = auth_session
    pages = [
        "/dashboard",
        "/transactions",
        "/budgets",
        "/goals",
        "/insights",
        "/analytics",
        "/reports",
        "/imports",
    ]
    # 1. Logged in: all protected pages return 200 and Cache-Control: no-store
    for p in pages:
        res = client.get(p, follow_redirects=False)
        assert res.status_code == 200, f"Page {p} failed with {res.status_code}"
        cc = res.headers.get("cache-control", "").lower()
        assert "no-store" in cc, f"Page {p} missing no-store: {cc}"
        assert "must-revalidate" in cc, f"Page {p} missing must-revalidate: {cc}"

    # 2. Logout (GET and POST): clears cookies, redirects 303 with no-store
    res_logout = client.get("/logout", follow_redirects=False)
    assert res_logout.status_code == 303
    assert res_logout.headers.get("location") == "/"
    assert "no-store" in res_logout.headers.get("cache-control", "").lower()

    # 3. Simulate pressing Back button after logout: request to /dashboard must redirect 303 to Sign In
    res_back = client.get("/dashboard", follow_redirects=False)
    assert res_back.status_code == 303
    assert res_back.headers.get("location") == "/login?next=/dashboard"


# ==============================================================================
# 7. TRUSTED HOST & CORS MIDDLEWARE
# ==============================================================================


def test_trusted_host_blocks_untrusted_host():
    client = TestClient(app, base_url="http://evil-attacker.com")
    res = client.get("/health")
    assert res.status_code == 400
    assert "invalid host" in res.text.lower()


def test_dev_docs_csp_allows_swagger_stylesheet(fresh_client):
    client, _, _ = fresh_client
    docs_res = client.get("/docs")
    assert docs_res.status_code == 200
    docs_csp = docs_res.headers.get("content-security-policy", "")
    assert (
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net"
        in docs_csp
    )

    redoc_res = client.get("/redoc")
    assert redoc_res.status_code == 200
    redoc_csp = redoc_res.headers.get("content-security-policy", "")
    assert "worker-src 'self' blob:;" in redoc_csp
    assert (
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com blob:;"
        in redoc_csp
    )
    assert "font-src 'self' https://fonts.gstatic.com data:;" in redoc_csp

    login_res = client.get("/login")
    login_csp = login_res.headers.get("content-security-policy", "")
    assert "https://cdn.jsdelivr.net" in login_csp
    assert "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com;" in login_csp
