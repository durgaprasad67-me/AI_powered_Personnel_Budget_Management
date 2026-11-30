import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from app.api.deps import (
    get_budget_service,
    get_goal_service,
    get_session_repository,
    get_transaction_service,
    get_user_repository,
)
from app.core.security import create_access_token, hash_password, hash_refresh_token
from app.main import app
from starlette.testclient import TestClient
from tests.fakes import (
    FakeBudgetRepository,
    FakeGoalRepository,
    FakeSessionRepository,
    FakeTransactionRepository,
    FakeUserRepository,
)


@pytest.fixture
def multi_user_setup():
    user_repo = FakeUserRepository()
    session_repo = FakeSessionRepository()
    tx_repo = FakeTransactionRepository()
    budget_repo = FakeBudgetRepository()
    goal_repo = FakeGoalRepository()

    app.dependency_overrides.clear()
    app.dependency_overrides[get_user_repository] = lambda: user_repo
    app.dependency_overrides[get_session_repository] = lambda: session_repo
    app.dependency_overrides[get_transaction_service] = lambda: app.state.get_tx_svc(
        tx_repo, budget_repo
    )
    app.dependency_overrides[get_budget_service] = lambda: app.state.get_bgt_svc(
        budget_repo
    )
    app.dependency_overrides[get_goal_service] = lambda: app.state.get_goal_svc(
        goal_repo
    )

    # Create User A
    user_a = asyncio.run(
        user_repo.create(
            {
                "username": "user_alice",
                "email": "alice@example.com",
                "password_hash": hash_password("Alice#Pass1!"),
            }
        )
    )
    sid_a = "session_alice_123"
    asyncio.run(
        session_repo.create_session(
            user_id=user_a["id"],
            session_id=sid_a,
            refresh_token_hash=hash_refresh_token("rf_alice"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            remember_me=True,
        )
    )
    token_a = create_access_token(user_id=user_a["id"], session_id=sid_a)

    # Create User B
    user_b = asyncio.run(
        user_repo.create(
            {
                "username": "user_bob",
                "email": "bob@example.com",
                "password_hash": hash_password("Bob#Pass1234!"),
            }
        )
    )
    sid_b = "session_bob_456"
    asyncio.run(
        session_repo.create_session(
            user_id=user_b["id"],
            session_id=sid_b,
            refresh_token_hash=hash_refresh_token("rf_bob"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            remember_me=True,
        )
    )
    token_b = create_access_token(user_id=user_b["id"], session_id=sid_b)

    csrf_token_val = "test_csrf_token_value_123"
    client_a = TestClient(app, base_url="http://localhost:8000")
    client_a.cookies.set("access_token", token_a)
    client_a.cookies.set("csrf_token", csrf_token_val)
    client_a.headers["X-CSRF-Token"] = csrf_token_val

    client_b = TestClient(app, base_url="http://localhost:8000")
    client_b.cookies.set("access_token", token_b)
    client_b.cookies.set("csrf_token", csrf_token_val)
    client_b.headers["X-CSRF-Token"] = csrf_token_val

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


# Helper to instantiate services
from app.services.budgets import BudgetService
from app.services.goals import GoalService
from app.services.transactions import TransactionService

app.state.get_tx_svc = lambda tx_r, bg_r: TransactionService(tx_r, bg_r)
app.state.get_bgt_svc = lambda bg_r: BudgetService(bg_r)
app.state.get_goal_svc = lambda g_r: GoalService(g_r)


# ==============================================================================
# 1. TRANSACTIONS USER_ID ISOLATION & NUMBERING
# ==============================================================================


def test_transactions_isolated_by_user_id(multi_user_setup):
    client_a = multi_user_setup["client_a"]
    client_b = multi_user_setup["client_b"]

    # Seed initial income so cash balance exists for both users
    init_a = client_a.post(
        "/api/v1/transactions",
        json={
            "amount": 1000.0,
            "transaction_type": "income",
            "category": "Salary",
            "description": "Alice Paycheck",
            "date": "2026-10-01",
        },
    )
    assert init_a.status_code == 201
    init_a_id = init_a.json()["id"]

    init_b = client_b.post(
        "/api/v1/transactions",
        json={
            "amount": 2000.0,
            "transaction_type": "income",
            "category": "Salary",
            "description": "Bob Paycheck",
            "date": "2026-10-01",
        },
    )
    assert init_b.status_code == 201
    init_b_id = init_b.json()["id"]

    # User A creates transaction
    res_a = client_a.post(
        "/api/v1/transactions",
        json={
            "amount": 75.50,
            "transaction_type": "expense",
            "category": "Food",
            "description": "Alice Grocery",
            "date": "2026-10-15",
        },
    )
    assert res_a.status_code == 201
    tx_a_id = res_a.json()["id"]

    # User B creates transaction
    res_b = client_b.post(
        "/api/v1/transactions",
        json={
            "amount": 120.00,
            "transaction_type": "expense",
            "category": "Utilities",
            "description": "Bob Electric",
            "date": "2026-10-16",
        },
    )
    assert res_b.status_code == 201
    tx_b_id = res_b.json()["id"]

    # Global incremental numbering logic preserved (_id numbers continue consecutively)
    assert int(init_b_id) > int(init_a_id)
    assert int(tx_a_id) > int(init_b_id)
    assert int(tx_b_id) > int(tx_a_id)

    # User A lists transactions -> sees only Alice's transactions
    list_a = client_a.get("/api/v1/transactions").json()
    assert list_a["total"] == 2
    assert {item["description"] for item in list_a["items"]} == {
        "Alice Paycheck",
        "Alice Grocery",
    }

    # User B lists transactions -> sees only Bob's transactions
    list_b = client_b.get("/api/v1/transactions").json()
    assert list_b["total"] == 2
    assert {item["description"] for item in list_b["items"]} == {
        "Bob Paycheck",
        "Bob Electric",
    }

    # User B cannot get User A's transaction
    get_other = client_b.get(f"/api/v1/transactions/{tx_a_id}")
    assert get_other.status_code == 404

    # User B cannot update User A's transaction
    update_other = client_b.patch(
        f"/api/v1/transactions/{tx_a_id}",
        json={"description": "Hacked Description"},
    )
    assert update_other.status_code == 404

    # User B cannot delete User A's transaction
    del_other = client_b.delete(f"/api/v1/transactions/{tx_a_id}")
    assert del_other.status_code == 404


# ==============================================================================
# 2. BUDGETS & GOALS USER_ID ISOLATION
# ==============================================================================


def test_budgets_and_goals_isolated_by_user_id(multi_user_setup):
    client_a = multi_user_setup["client_a"]
    client_b = multi_user_setup["client_b"]

    # User A creates a budget
    b_res_a = client_a.post(
        "/api/v1/budgets",
        json={
            "name": "Alice Dining",
            "amount": 300.0,
            "category": "Food",
            "transaction_type": "expense",
            "start_date": "2026-10-01",
        },
    )
    assert b_res_a.status_code == 201
    b_a_id = b_res_a.json()["id"]

    # User B lists budgets -> sees 0
    b_list_b = client_b.get("/api/v1/budgets").json()
    assert b_list_b["total"] == 0

    # User B cannot get or delete Alice's budget
    assert client_b.get(f"/api/v1/budgets/{b_a_id}").status_code == 404
    assert client_b.delete(f"/api/v1/budgets/{b_a_id}").status_code == 404

    # User A creates a goal
    g_res_a = client_a.post(
        "/api/v1/financial-goals",
        json={
            "name": "Alice Vacation",
            "target_amount": 2500.0,
            "target_date": "2027-06-01",
            "description": "Vacation fund",
        },
    )
    assert g_res_a.status_code == 201
    g_a_id = g_res_a.json()["id"]

    # User B lists goals -> sees 0
    g_list_b = client_b.get("/api/v1/financial-goals").json()
    assert g_list_b["total"] == 0
    assert client_b.get(f"/api/v1/financial-goals/{g_a_id}").status_code == 404


# ==============================================================================
# 3. LOGOUT ENDPOINT & COOKIE CLEARING
# ==============================================================================


def test_logout_revokes_session_and_clears_cookies(multi_user_setup):
    client_a = multi_user_setup["client_a"]

    # User A is currently authenticated
    me_before = client_a.get("/api/auth/me")
    assert me_before.status_code == 200

    # User A logs out
    logout_res = client_a.post("/api/auth/logout", follow_redirects=False)
    assert logout_res.status_code == 303
    assert logout_res.headers["location"] == "/"

    # Calling /me now returns 401
    me_after = client_a.get("/api/auth/me")
    assert me_after.status_code == 401
