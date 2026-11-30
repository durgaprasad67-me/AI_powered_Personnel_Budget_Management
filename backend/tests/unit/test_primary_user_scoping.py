import asyncio
from datetime import datetime, timezone, timedelta
import pytest
from starlette.testclient import TestClient

from app.api.deps import (
    get_budget_service,
    get_goal_service,
    get_session_repository,
    get_transaction_service,
    get_user_repository,
)
from app.core.security import create_access_token, hash_password, hash_refresh_token
from app.core.user_context import (
    DEFAULT_CURRENT_USER_ID,
    build_user_scope_filter,
)
from app.main import app
from app.services.budgets import BudgetService
from app.services.goals import GoalService
from app.services.transactions import TransactionService
from tests.fakes import (
    FakeBudgetRepository,
    FakeGoalRepository,
    FakeSessionRepository,
    FakeTransactionRepository,
    FakeUserRepository,
)


@pytest.fixture
def isolation_env():
    user_repo = FakeUserRepository()
    session_repo = FakeSessionRepository()
    tx_repo = FakeTransactionRepository()
    budget_repo = FakeBudgetRepository()
    goal_repo = FakeGoalRepository()

    app.dependency_overrides.clear()
    app.dependency_overrides[get_user_repository] = lambda: user_repo
    app.dependency_overrides[get_session_repository] = lambda: session_repo
    app.dependency_overrides[get_transaction_service] = lambda: TransactionService(tx_repo, budget_repo)
    app.dependency_overrides[get_budget_service] = lambda: BudgetService(budget_repo)
    app.dependency_overrides[get_goal_service] = lambda: GoalService(goal_repo)

    # 1. Register User A
    user_a = asyncio.run(
        user_repo.create(
            {
                "username": "user_alpha",
                "email": "alpha@example.com",
                "password_hash": hash_password("Alpha#Secure123!"),
            }
        )
    )
    sid_a = "session_alpha_1"
    asyncio.run(
        session_repo.create_session(
            user_id=user_a["id"],
            session_id=sid_a,
            refresh_token_hash=hash_refresh_token("rf_alpha"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            remember_me=True,
        )
    )
    token_a = create_access_token(user_id=user_a["id"], session_id=sid_a)

    # 2. Register User B
    user_b = asyncio.run(
        user_repo.create(
            {
                "username": "user_beta",
                "email": "beta@example.com",
                "password_hash": hash_password("Beta#Secure123!"),
            }
        )
    )
    sid_b = "session_beta_1"
    asyncio.run(
        session_repo.create_session(
            user_id=user_b["id"],
            session_id=sid_b,
            refresh_token_hash=hash_refresh_token("rf_beta"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            remember_me=True,
        )
    )
    token_b = create_access_token(user_id=user_b["id"], session_id=sid_b)

    csrf_val = "csrf_token_test_123"
    client_a = TestClient(app, base_url="http://localhost:8000")
    client_a.cookies.set("access_token", token_a)
    client_a.cookies.set("csrf_token", csrf_val)
    client_a.headers["X-CSRF-Token"] = csrf_val

    client_b = TestClient(app, base_url="http://localhost:8000")
    client_b.cookies.set("access_token", token_b)
    client_b.cookies.set("csrf_token", csrf_val)
    client_b.headers["X-CSRF-Token"] = csrf_val

    yield {
        "client_a": client_a,
        "client_b": client_b,
        "user_a": user_a,
        "user_b": user_b,
        "tx_repo": tx_repo,
        "budget_repo": budget_repo,
        "goal_repo": goal_repo,
    }

    app.dependency_overrides.clear()


def test_strict_scope_filter():
    """Verify that user filter never generates $or or legacy clauses."""
    scope = build_user_scope_filter("user_123")
    assert scope == {"user_id": "user_123"}
    assert "$or" not in scope

    with pytest.raises(ValueError):
        build_user_scope_filter("")


def test_user_data_isolation(isolation_env):
    """User A data is strictly invisible and inaccessible to User B."""
    client_a = isolation_env["client_a"]
    client_b = isolation_env["client_b"]

    # User A creates income transaction first to establish positive cash balance
    inc_res = client_a.post(
        "/api/v1/transactions",
        json={
            "amount": 5000.0,
            "transaction_type": "income",
            "category": "Salary",
            "description": "User A Salary",
            "date": "2026-10-01",
        },
    )
    assert inc_res.status_code == 201

    # User A creates an expense transaction
    tx_res = client_a.post(
        "/api/v1/transactions",
        json={
            "amount": 500.0,
            "transaction_type": "expense",
            "category": "Food",
            "description": "User A Groceries",
            "date": "2026-10-10",
        },
    )
    assert tx_res.status_code == 201
    tx_a_id = tx_res.json()["id"]

    # User A creates a budget
    b_res = client_a.post(
        "/api/v1/budgets",
        json={
            "name": "User A Budget",
            "amount": 2000.0,
            "category": "Food",
            "transaction_type": "expense",
            "start_date": "2026-10-01",
        },
    )
    assert b_res.status_code == 201

    # User A creates a financial goal
    g_res = client_a.post(
        "/api/v1/financial-goals",
        json={
            "name": "User A Goal",
            "target_amount": 10000.0,
            "current_amount": 1000.0,
            "target_date": "2027-12-31",
            "description": "User A fund",
        },
    )
    assert g_res.status_code == 201

    # User A lists transactions, budgets, goals -> sees 2 transactions, 1 budget, 1 goal
    assert client_a.get("/api/v1/transactions").json()["total"] == 2
    assert client_a.get("/api/v1/budgets").json()["total"] == 1
    assert client_a.get("/api/v1/financial-goals").json()["total"] == 1

    # User B lists transactions, budgets, goals -> sees 0 (clean empty state)
    assert client_b.get("/api/v1/transactions").json()["total"] == 0
    assert client_b.get("/api/v1/budgets").json()["total"] == 0
    assert client_b.get("/api/v1/financial-goals").json()["total"] == 0

    # User B attempts to GET User A's transaction ID -> 404 Not Found
    get_resp = client_b.get(f"/api/v1/transactions/{tx_a_id}")
    assert get_resp.status_code == 404

    # User B attempts to PATCH User A's transaction ID -> 404 Not Found
    patch_resp = client_b.patch(
        f"/api/v1/transactions/{tx_a_id}",
        json={"amount": 999.0},
    )
    assert patch_resp.status_code == 404

    # User B attempts to DELETE User A's transaction ID -> 404 Not Found
    del_resp = client_b.delete(f"/api/v1/transactions/{tx_a_id}")
    assert del_resp.status_code == 404

    # User A can still retrieve the transaction intact
    a_get_resp = client_a.get(f"/api/v1/transactions/{tx_a_id}")
    assert a_get_resp.status_code == 200
    assert a_get_resp.json()["amount"] == 500.0
