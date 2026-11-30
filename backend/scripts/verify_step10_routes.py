import asyncio
import sys
from pathlib import Path

# Add backend directory to path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from datetime import datetime, timezone, timedelta
import jwt
from starlette.testclient import TestClient

from app.main import app
from app.core.config import get_settings
from app.api.deps import get_session_repository, get_user_repository
from app.core.security import create_access_token, hash_password, hash_refresh_token
from tests.fakes import (
    FakeSessionRepository,
    FakeUserRepository,
    FakeAnalyticsRepository,
    FakeBudgetRepository,
    FakeGoalRepository,
    FakeTransactionRepository,
)
from app.services.analytics import AnalyticsService
from app.services.budgets import BudgetService
from app.services.goals import GoalService
from app.services.transactions import TransactionService
from app.api.deps import (
    get_analytics_service,
    get_budget_service,
    get_goal_service,
    get_transaction_service,
    get_rag_document_repository,
    get_insight_service,
)


def run_checks():
    settings = get_settings()
    fake_user_repo = FakeUserRepository()
    fake_session_repo = FakeSessionRepository()
    fake_tx_repo = FakeTransactionRepository()
    fake_b_repo = FakeBudgetRepository(transaction_repository=fake_tx_repo)
    fake_g_repo = FakeGoalRepository()
    fake_a_repo = FakeAnalyticsRepository()

    class FakeRAGDocRepo:
        async def list_for_user(self, user_id: str):
            return []

    class FakeInsightService:
        async def extract_transaction(self, req):
            from datetime import date

            return {
                "amount": 500.0,
                "transaction_type": "expense",
                "category": "Food & Dining",
                "description": "Dinner",
                "date": date.today().isoformat(),
                "confidence": 0.95,
                "requires_confirmation": True,
            }

    app.dependency_overrides.clear()
    app.dependency_overrides[get_user_repository] = lambda: fake_user_repo
    app.dependency_overrides[get_session_repository] = lambda: fake_session_repo
    app.dependency_overrides[get_analytics_service] = lambda: AnalyticsService(
        fake_a_repo
    )
    app.dependency_overrides[get_budget_service] = lambda: BudgetService(fake_b_repo)
    app.dependency_overrides[get_goal_service] = lambda: GoalService(fake_g_repo)
    app.dependency_overrides[get_transaction_service] = lambda: TransactionService(
        fake_tx_repo, fake_b_repo
    )
    app.dependency_overrides[get_rag_document_repository] = lambda: FakeRAGDocRepo()
    app.dependency_overrides[get_insight_service] = lambda: FakeInsightService()

    client = TestClient(app, base_url="http://localhost:8000")

    # Setup verified user and session
    user = asyncio.run(
        fake_user_repo.create(
            {
                "username": "verified_user",
                "email": "verified@example.com",
                "password_hash": hash_password("Valid#Pass2026!"),
            }
        )
    )
    sid = "verified_session_sid_777"
    asyncio.run(
        fake_session_repo.create_session(
            user_id=user["id"],
            session_id=sid,
            refresh_token_hash=hash_refresh_token("valid_rf_hash"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            remember_me=True,
        )
    )

    valid_token = create_access_token(user_id=user["id"], session_id=sid)
    garbage_token = "invalid.garbage.token"
    expired_token = jwt.encode(
        {
            "sub": user["id"],
            "sid": sid,
            "exp": datetime.now(timezone.utc) - timedelta(hours=1),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    tampered_token = jwt.encode(
        {
            "sub": user["id"],
            "sid": sid,
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        "tampered_secret_key_12345678901234567890",
        algorithm=settings.jwt_algorithm,
    )

    token_scenarios = [
        ("No Cookie", None),
        ("Garbage Cookie", garbage_token),
        ("Expired Token", expired_token),
        ("Tampered Token", tampered_token),
        ("Valid Token", valid_token),
    ]

    protected_pages = [
        "/dashboard",
        "/transactions",
        "/budgets",
        "/goals",
        "/insights",
        "/analytics",
        "/reports",
        "/imports",
    ]

    csrf_token = "test_csrf_token_secret_123"

    protected_apis = [
        ("/api/auth/me", "GET", None),
        ("/api/v1/dashboard?month=2026-10", "GET", None),
        ("/api/v1/transactions", "GET", None),
        ("/api/v1/budgets", "GET", None),
        ("/api/v1/financial-goals", "GET", None),
        ("/api/v1/reports/transactions?value=2026-10", "GET", None),
        ("/api/v1/ai/rag/documents", "GET", None),
        (
            "/api/v1/ai/extract-transaction",
            "POST",
            {"text": "Spent 500 on dinner yesterday"},
        ),
    ]

    print("=" * 115)
    print("STEP 8 - FINAL VERIFICATION MATRIX: PROTECTED PAGES")
    print("=" * 115)
    print(
        f"{'Page Route':<20} | {'Token Scenario':<16} | {'Status':<6} | {'Result Action':<40} | {'Status'}"
    )
    print("-" * 115)

    all_passed = True

    for page in protected_pages:
        for scen_name, token_val in token_scenarios:
            client.cookies.clear()
            if token_val:
                client.cookies.set("access_token", token_val)

            res = client.get(page, follow_redirects=False)
            if scen_name == "Valid Token":
                passed = (
                    res.status_code == 200
                    and "no-store" in res.headers.get("cache-control", "").lower()
                )
                action = "200 OK (Cache-Control: no-store)"
            else:
                passed = res.status_code == 303 and res.headers.get(
                    "location", ""
                ).startswith("/?next=")
                action = f"303 Redirect -> {res.headers.get('location')}"

            if not passed:
                all_passed = False
            status_label = "PASS" if passed else "FAIL"
            print(
                f"{page:<20} | {scen_name:<16} | {res.status_code:<6} | {action:<40} | {status_label}"
            )

    print("\n" + "=" * 115)
    print("STEP 8 - FINAL VERIFICATION MATRIX: PROTECTED APIS")
    print("=" * 115)
    print(
        f"{'API Endpoint':<38} | {'Token Scenario':<16} | {'Status':<6} | {'Result Action':<35} | {'Status'}"
    )
    print("-" * 115)

    for endpoint, method, body in protected_apis:
        for scen_name, token_val in token_scenarios:
            client.cookies.clear()
            headers = {}
            if token_val:
                client.cookies.set("access_token", token_val)
                if method == "POST":
                    client.cookies.set("csrf_token", csrf_token)
                    headers["x-csrf-token"] = csrf_token

            if method == "GET":
                res = client.get(endpoint, headers=headers, follow_redirects=False)
            else:
                res = client.post(
                    endpoint, json=body, headers=headers, follow_redirects=False
                )

            if scen_name == "Valid Token":
                passed = res.status_code == 200
                action = "200 OK JSON"
            else:
                is_json = "application/json" in res.headers.get("content-type", "")
                passed = res.status_code == 401 and is_json
                action = "401 JSON"

            if not passed:
                all_passed = False
            status_label = "PASS" if passed else "FAIL"
            print(
                f"{endpoint:<38} | {scen_name:<16} | {res.status_code:<6} | {action:<35} | {status_label}"
            )

    print("\n" + "=" * 115)
    print("STEP 8 - ADDITIONAL SCENARIOS: STATIC, DATA, LOGOUT, & AUTH REDIRECTS")
    print("=" * 115)

    # 1. Sign In while already logged in (tested while session is active)
    client.cookies.clear()
    client.cookies.set("access_token", valid_token)
    res_signin = client.get("/", follow_redirects=False)
    res_signup = client.get("/signup", follow_redirects=False)
    res_next = client.get("/?next=/analytics", follow_redirects=False)
    auth_redirect_passed = (
        res_signin.status_code == 303
        and res_signin.headers.get("location") == "/dashboard"
        and res_signup.status_code == 303
        and res_signup.headers.get("location") == "/dashboard"
        and res_next.status_code == 303
        and res_next.headers.get("location") == "/analytics"
    )
    if not auth_redirect_passed:
        all_passed = False
    print(
        f"Sign In while Logged In: / -> {res_signin.headers.get('location')}, /signup -> {res_signup.headers.get('location')}, /?next=/analytics -> {res_next.headers.get('location')} [{'PASS' if auth_redirect_passed else 'FAIL'}]"
    )

    # 2. Direct static HTML and uppercase variants
    static_checks = [
        ("/static/INDEX.HTML", "303 Redirect to Sign In"),
        ("//static/INDEX.HTML", "303 Redirect to Sign In"),
        ("/static/DASHBOARD.HTML", "303 Redirect to Sign In"),
        ("/frontend/html/dashboard.html", "303 Redirect to Sign In"),
        ("/static/css/auth.css", "200 OK Asset"),
        ("/static/js/api.js", "200 OK Asset"),
    ]
    client.cookies.clear()
    for path, desc in static_checks:
        res = client.get(path, follow_redirects=False)
        passed = res.status_code in (200, 303)
        if "303" in desc:
            passed = res.status_code == 303 and res.headers.get(
                "location", ""
            ).startswith("/?next=")
        elif "200" in desc:
            passed = res.status_code == 200
        if not passed:
            all_passed = False
        print(
            f"Static: {path:<30} -> {res.status_code} ({desc}) [{'PASS' if passed else 'FAIL'}]"
        )

    # 3. Data files direct access
    data_checks = [
        "/data/transactions_sample.csv",
        "/DATA/TRANSACTIONS_SAMPLE.CSV",
        "/data/sample.json",
    ]
    for path in data_checks:
        res = client.get(path, follow_redirects=False)
        passed = res.status_code == 401 and "application/json" in res.headers.get(
            "content-type", ""
        )
        if not passed:
            all_passed = False
        print(
            f"Data:   {path:<30} -> {res.status_code} JSON [{'PASS' if passed else 'FAIL'}]"
        )

    # 4. Logout then Back (revokes session and tests subsequent access)
    client.cookies.set("access_token", valid_token)
    res_dash = client.get("/dashboard", follow_redirects=False)
    res_logout = client.get("/logout", follow_redirects=False)
    client.cookies.clear()  # Browser deletes cookie upon receiving Set-Cookie expire
    res_back = client.get("/dashboard", follow_redirects=False)
    logout_back_passed = (
        res_dash.status_code == 200
        and res_logout.status_code == 303
        and res_logout.headers.get("location") == "/"
        and res_back.status_code == 303
        and res_back.headers.get("location") == "/?next=/dashboard"
    )
    if not logout_back_passed:
        all_passed = False
    print(
        f"Logout then Back: /dashboard -> {res_dash.status_code}, /logout -> {res_logout.status_code}, Back -> {res_back.status_code} [{'PASS' if logout_back_passed else 'FAIL'}]"
    )

    print("\n" + "=" * 115)
    print(f"OVERALL MATRIX RESULT: {'ALL PASS' if all_passed else 'FAIL'}")
    print("=" * 115)

    app.dependency_overrides.clear()
    return all_passed


if __name__ == "__main__":
    success = run_checks()
    sys.exit(0 if success else 1)
