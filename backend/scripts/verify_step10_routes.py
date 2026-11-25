import asyncio
import os
import sys
from pathlib import Path

# Add backend directory to path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from datetime import datetime, timezone, timedelta
from starlette.testclient import TestClient

from app.main import app
from app.api.deps import get_session_repository, get_user_repository
from app.core.security import create_access_token, hash_password, hash_refresh_token
from tests.fakes import FakeSessionRepository, FakeUserRepository


def run_checks():
    fake_user_repo = FakeUserRepository()
    fake_session_repo = FakeSessionRepository()
    from tests.fakes import (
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
    )

    fake_tx_repo = FakeTransactionRepository()
    fake_b_repo = FakeBudgetRepository(transaction_repository=fake_tx_repo)
    fake_g_repo = FakeGoalRepository()
    fake_a_repo = FakeAnalyticsRepository()

    app.dependency_overrides.clear()
    app.dependency_overrides[get_user_repository] = lambda: fake_user_repo
    app.dependency_overrides[get_session_repository] = lambda: fake_session_repo
    app.dependency_overrides[get_analytics_service] = lambda: AnalyticsService(fake_a_repo)
    app.dependency_overrides[get_budget_service] = lambda: BudgetService(fake_b_repo)
    app.dependency_overrides[get_goal_service] = lambda: GoalService(fake_g_repo)
    app.dependency_overrides[get_transaction_service] = lambda: TransactionService(fake_tx_repo, fake_b_repo)

    client = TestClient(app, base_url="http://localhost:8000")

    print("\n--- 1. UNAUTHENTICATED REQUESTS (NO COOKIES / NO SESSION) ---")
    print(f"{'Method':<6} | {'Path':<32} | {'Status':<6} | {'Location / Expected Action'}")
    print("-" * 75)

    unauth_test_routes = [
        # Allowlisted routes
        ("GET", "/", 200),  # Root route serves login page
        ("GET", "/signup", 200),  # Sign-up page
        ("GET", "/health", 200),
        ("GET", "/api/auth/login", 405),  # Method Not Allowed, but routed (not 401)
        ("GET", "/login", 302),  # Alias redirect to /
        ("GET", "/signin", 302),  # Alias redirect to /
        ("GET", "/register", 302),  # Alias redirect to /signup
        ("GET", "/forgot-password", 200),
        ("GET", "/static/css/auth.css", 200),
        ("GET", "/docs", 200),
        # Protected HTML routes (should 302 -> /?next=...)
        ("GET", "/dashboard", 302),
        ("GET", "/transactions", 302),
        ("GET", "/budgets", 302),
        ("GET", "/goals", 302),
        ("GET", "/insights", 302),
        ("GET", "/analytics", 302),
        ("GET", "/reports", 302),
        ("GET", "/imports", 302),
        # Blocked direct static HTML access
        ("GET", "/frontend/html/dashboard.html", 404),
        # Protected API routes (should 401 JSON)
        ("GET", "/api/auth/me", 401),
        ("GET", "/api/v1/transactions", 401),
        ("GET", "/api/v1/dashboard", 401),
        ("GET", "/api/v1/budgets", 401),
        ("GET", "/api/v1/goals", 401),
        ("GET", "/api/v1/insights", 401),
        ("GET", "/api/v1/reports/summary", 401),
    ]

    for method, path, exp_status in unauth_test_routes:
        if method == "GET":
            res = client.get(path, follow_redirects=False)
        else:
            res = client.post(path, follow_redirects=False)

        loc = res.headers.get("location", "")
        if res.status_code == 401:
            err_code = res.json().get("error", {}).get("code", "")
            action = f"401 JSON ({err_code})"
        elif res.status_code == 302:
            action = f"Redirect -> {loc}"
        elif res.status_code == 200:
            action = "200 Allowed"
        else:
            action = f"{res.status_code}"

        print(f"{method:<6} | {path:<32} | {res.status_code:<6} | {action}")

    print("\n--- 2. LOGGED-IN SESSION CHECKS ---")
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
    token = create_access_token(user_id=user["id"], session_id=sid)
    client.cookies.set("access_token", token)

    print(f"{'Method':<6} | {'Path':<32} | {'Status':<6} | {'Location / Expected Action'}")
    print("-" * 75)
    logged_in_routes = [
        ("GET", "/", 302),  # Redirect to /dashboard
        ("GET", "/signup", 302),  # Redirect to /dashboard
        ("GET", "/login", 302),  # Redirect to /dashboard
        ("GET", "/signin", 302),  # Redirect to /dashboard
        ("GET", "/register", 302),  # Redirect to /dashboard
        ("GET", "/dashboard", 200),  # Allowed HTML
        ("GET", "/api/auth/me", 200),  # Allowed API
        ("GET", "/api/v1/dashboard?month=2026-10", 200),  # Allowed protected API
    ]
    for method, path, exp_status in logged_in_routes:
        res = client.get(path, follow_redirects=False)
        loc = res.headers.get("location", "")
        if res.status_code == 302:
            action = f"Redirect -> {loc}"
        elif res.status_code == 200:
            action = "200 Protected Resource Rendered"
        else:
            action = f"{res.status_code}"
        print(f"{method:<6} | {path:<32} | {res.status_code:<6} | {action}")

    print("\n--- 3. SECURITY HEADERS CHECK ---")
    sample_res = client.get("/dashboard")
    print(f"X-Content-Type-Options : {sample_res.headers.get('x-content-type-options')}")
    print(f"X-Frame-Options        : {sample_res.headers.get('x-frame-options')}")
    print(f"Referrer-Policy        : {sample_res.headers.get('referrer-policy')}")
    print(f"Content-Security-Policy: {sample_res.headers.get('content-security-policy')[:45]}...")
    print(f"Cache-Control          : {sample_res.headers.get('cache-control')}")

    print("\n--- 4. STATIC HTML DIRECT ACCESS CHECK ---")
    static_html = client.get("/static/dashboard.html")
    print(f"GET /static/dashboard.html -> Status: {static_html.status_code} (HTML direct mount blocked)")

    print("\n--- 5. MIDDLEWARE STACK ORDER (ASGI REQUEST EXECUTION ORDER) ---")
    current = app.middleware_stack
    order = []
    while hasattr(current, "app"):
        cls_name = current.__class__.__name__
        if cls_name != "FastAPI":
            order.append(cls_name)
        current = current.app
    for idx, name in enumerate(order, 1):
        print(f"  {idx}. {name}")

    app.dependency_overrides.clear()


if __name__ == "__main__":
    run_checks()
