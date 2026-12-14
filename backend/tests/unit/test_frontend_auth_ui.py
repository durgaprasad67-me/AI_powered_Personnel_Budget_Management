from pathlib import Path

import pytest
from app.main import app
from starlette.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"


@pytest.fixture
def client():
    return TestClient(app, base_url="http://localhost:8000")


def test_landing_login_and_register_pages_serve_200(client):
    res_root = client.get("/")
    assert res_root.status_code == 200
    assert "text/html" in res_root.headers.get("content-type", "")
    assert "FinSight AI" in res_root.text
    assert 'href="login.html"' in res_root.text
    assert "mailto:thenepallidurgaprasad@gmail.com" in res_root.text
    assert 'aria-expanded="false"' in res_root.text

    res_login = client.get("/login")
    assert res_login.status_code == 200
    assert "text/html" in res_login.headers.get("content-type", "")
    assert "Sign In | FinSight AI" in res_login.text

    res_reg = client.get("/register")
    assert res_reg.status_code == 200
    assert "text/html" in res_reg.headers.get("content-type", "")
    assert "Sign Up - FinSight AI" in res_reg.text


def test_login_page_matches_all_ui_requirements(client):
    res = client.get("/login")
    assert res.status_code == 200
    content = res.text

    # 1. Split layout with hero image and alt text
    assert 'class="auth-hero-column"' in content
    assert (
        'src="/static/assets/images/auth-hero.png"' in content
        or 'src="/static/images/auth-hero.png"' in content
    )
    assert 'alt="FinSight AI - Take Control of Your Finances' in content

    # 2. Login field with placeholder "Email or Username" and type="text"
    assert 'placeholder="Email or Username"' in content
    assert 'type="text"' in content
    assert 'name="identifier"' in content

    # 3. Eye toggle on password
    assert 'id="togglePasswordBtn"' in content

    # 4. Remember Me checkbox
    assert 'id="rememberMe"' in content
    assert "Remember Me" in content

    # 5. Forgot Password link to stub page
    assert 'href="/forgot-password"' in content

    # 6. Caps Lock warning
    assert 'id="capsWarning"' in content
    assert "Caps Lock is ON" in content

    # 7. Button with pending spinner
    assert 'id="submitBtn"' in content
    assert 'class="btn-spinner"' in content

    # 8. Script references for api.js, validators.js, and auth.js
    assert 'src="/static/js/api.js"' in content
    assert 'src="/static/js/validators.js"' in content
    assert 'src="/static/js/auth.js"' in content


def test_register_page_matches_all_ui_requirements(client):
    res = client.get("/register")
    assert res.status_code == 200
    content = res.text

    # 1. Split layout with hero image
    assert 'class="auth-hero-column"' in content
    assert (
        'src="/static/assets/images/auth-hero.png"' in content
        or 'src="/static/images/auth-hero.png"' in content
    )

    # 2. Username, Email, Password, Confirm Password fields
    assert 'name="username"' in content
    assert 'name="email"' in content
    assert 'name="password"' in content
    assert 'name="confirm_password"' in content

    # 3. Strength meter and checklist
    assert 'id="pwdStrengthContainer"' in content
    assert 'id="strengthBars"' in content
    assert 'id="pwdChecklist"' in content
    assert 'id="ruleLength"' in content
    assert 'id="ruleUpper"' in content
    assert 'id="ruleLower"' in content
    assert 'id="ruleNumber"' in content
    assert 'id="ruleSpecial"' in content

    # 4. Eye toggle on both password fields
    assert 'id="togglePasswordBtn"' in content
    assert 'id="toggleConfirmPasswordBtn"' in content

    # 5. Caps Lock warnings
    assert 'id="capsWarning"' in content
    assert 'id="confirmCapsWarning"' in content


def test_forgot_password_page_matches_all_ui_requirements(client):
    res = client.get("/forgot-password")
    assert res.status_code == 200
    content = res.text

    # 1. Split layout with hero image
    assert 'class="auth-split-layout"' in content
    assert 'class="auth-hero-column"' in content
    assert (
        'src="/static/assets/images/auth-hero.png"' in content
        or 'src="/static/images/auth-hero.png"' in content
    )

    # 2. Identifier, New Password, Confirm Password fields
    assert 'name="identifier"' in content
    assert 'name="password"' in content
    assert 'name="confirm_password"' in content

    # 3. Strength meter and checklist
    assert 'id="pwdStrengthContainer"' in content
    assert 'id="strengthBars"' in content
    assert 'id="pwdChecklist"' in content
    assert 'id="ruleLength"' in content
    assert 'id="ruleUpper"' in content
    assert 'id="ruleLower"' in content
    assert 'id="ruleNumber"' in content
    assert 'id="ruleSpecial"' in content

    # 4. Eye toggle on both password fields
    assert 'id="togglePasswordBtn"' in content
    assert 'id="toggleConfirmPasswordBtn"' in content

    # 5. Caps Lock warnings
    assert 'id="capsWarning"' in content
    assert 'id="confirmCapsWarning"' in content

    # 6. Back to Sign In
    assert "Back to Sign In" in content

    # 7. Scripts
    assert 'src="/static/js/api.js"' in content
    assert 'src="/static/js/validators.js"' in content
    assert 'src="/static/js/auth.js"' in content


def test_auth_css_contains_split_layout_and_responsive_rules(client):
    res = client.get("/static/css/auth.css")
    assert res.status_code == 200
    css = res.text

    # Split layout columns
    assert ".auth-split-layout" in css
    assert ".auth-hero-column" in css
    assert ".auth-card-column" in css

    # 55% / 45% flex split
    assert "55%" in css
    assert "45%" in css

    # Responsive hide under 900px
    assert "@media (max-width: 900px)" in css
    assert "display: none" in css


def test_static_assets_served_correctly(client):
    # CSS
    assert client.get("/static/css/auth.css").status_code == 200
    assert client.get("/css/auth.css").status_code == 200

    # JS
    assert client.get("/static/js/validators.js").status_code == 200
    assert client.get("/static/js/api.js").status_code == 200
    assert client.get("/static/js/auth.js").status_code == 200
    assert client.get("/js/auth.js").status_code == 200

    # Image & Icons (both /static/assets/... and direct alias /static/images/...)
    assert client.get("/static/assets/images/auth-hero.png").status_code == 200
    assert client.get("/static/images/auth-hero.png").status_code == 200
    assert client.get("/static/assets/icons/dashboard_icon.png").status_code == 200

    # Direct HTML access is blocked (redirects 303 to Sign In)
    res_html = client.get("/frontend/html/dashboard.html", follow_redirects=False)
    assert res_html.status_code == 303
    assert "/login?next=" in res_html.headers.get("location", "")


def test_all_workspace_pages_have_dynamic_user_name_attributes():
    from app.api.deps import get_current_user

    app.dependency_overrides[get_current_user] = lambda: {
        "id": "123",
        "username": "DemoUser",
        "email": "demouser@example.com",
    }
    test_client = TestClient(app, base_url="http://localhost:8000")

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

    try:
        # Check /api/auth/me endpoint returns username and email
        me_res = test_client.get("/api/auth/me")
        assert me_res.status_code == 200
        me_data = me_res.json()
        assert me_data["success"] is True
        assert me_data["user"]["username"] == "DemoUser"
        assert me_data["user"]["email"] == "demouser@example.com"

        # Check all protected pages have data-user-name and data-user-initial attributes
        for p in pages:
            res = test_client.get(p)
            assert res.status_code == 200, f"Page {p} failed with {res.status_code}"
            assert "data-user-name" in res.text, f"Page {p} missing data-user-name"
            assert "data-user-initial" in res.text, (
                f"Page {p} missing data-user-initial"
            )

        # Check scripts contain dynamic sync logic
        api_js = test_client.get("/static/js/api.js").text
        assert "syncUserProfile" in api_js
        assert "/api/auth/me" in api_js
        assert "finsight_user_name" in api_js

        app_js = test_client.get("/static/js/app.js").text
        assert "/api/auth/me" in app_js
        assert "finsight_user_name" in app_js

        dash_js = test_client.get("/static/js/dashboard.js").text
        assert "/api/auth/me" in dash_js
        assert "loadCurrentUserProfile" in dash_js
        assert "finsight_user_name" in dash_js
    finally:
        app.dependency_overrides.clear()


def test_all_protected_pages_have_anti_flash_auth_guard():
    protected_html_files = [
        "dashboard.html",
        "transactions.html",
        "budgets.html",
        "goals.html",
        "insights.html",
        "analytics.html",
        "reports.html",
        "imports.html",
    ]
    html_dir = FRONTEND_DIR / "html"
    for filename in protected_html_files:
        filepath = html_dir / filename
        assert filepath.exists(), f"{filename} does not exist"
        content = filepath.read_text(encoding="utf-8")
        assert (
            '<style id="auth-guard-style">body { display: none !important; }</style>'
            in content
        ), f"{filename} missing auth-guard-style"
        assert "/api/auth/me" in content, f"{filename} missing /api/auth/me check"
        assert 'credentials: "include"' in content, (
            f"{filename} missing credentials include"
        )
        assert "window.location.replace" in content, (
            f"{filename} missing location.replace"
        )
        assert "auth_expired_banner" in content, (
            f"{filename} missing auth_expired_banner"
        )
        assert "pageshow" in content, f"{filename} missing pageshow event handler"
        assert "event.persisted" in content, f"{filename} missing event.persisted check"

    # Also assert shared JS files handle pageshow with event.persisted
    api_js = (FRONTEND_DIR / "static" / "js" / "api.js").read_text(encoding="utf-8")
    assert "pageshow" in api_js
    assert "event.persisted" in api_js

    app_js = (FRONTEND_DIR / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "pageshow" in app_js
    assert "event.persisted" in app_js

    public_html_files = [
        "login.html",
        "register.html",
        "forgot-password.html",
    ]
    for filename in public_html_files:
        filepath = html_dir / filename
        assert filepath.exists(), f"{filename} does not exist"
        content = filepath.read_text(encoding="utf-8")
        assert "auth-guard-style" not in content, (
            f"Public page {filename} must not have auth-guard-style"
        )


def test_responsive_css_guards_prevent_overflow_and_modal_overlap(client):
    app_css = client.get("/static/css/app.css").text
    assert "overflow-x: clip;" in app_css
    assert ".modal { position: fixed; inset: 0; z-index: 200;" in app_css
    assert ".card-header { display: flex; flex-wrap: wrap;" in app_css

    dash_css = client.get("/static/css/dashboard.css").text
    assert ".lower-grid {\n  display: grid;" in dash_css
    assert "grid-template-columns: repeat(3, minmax(0, 1fr));" in dash_css
    assert "overflow-x: clip;" in dash_css

    reports_css = client.get("/static/css/reports-page.css").text
    assert ".report-download .field-pair" in reports_css
