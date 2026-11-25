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
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, hash_refresh_token
from app.core.user_context import (
    DEFAULT_CURRENT_USER_ID,
    build_user_scope_filter,
    is_primary_identifier,
    is_primary_user,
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
def primary_user_env():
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

    # 1. Seed initial data belonging to DEFAULT_CURRENT_USER_ID (and untagged)
    asyncio.run(
        tx_repo.create(
            {
                "amount": 5000.0,
                "transaction_type": "income",
                "category": "Salary",
                "description": "Default User Salary",
                "date": "2026-10-01",
            },
            user_id=DEFAULT_CURRENT_USER_ID,
        )
    )
    asyncio.run(
        tx_repo.create(
            {
                "amount": 150.0,
                "transaction_type": "expense",
                "category": "Food",
                "description": "Default User Groceries",
                "date": "2026-10-05",
            },
            user_id=DEFAULT_CURRENT_USER_ID,
        )
    )
    asyncio.run(
        budget_repo.create(
            {
                "name": "Default Monthly Food",
                "amount": 600.0,
                "category": "Food",
                "transaction_type": "expense",
                "start_date": "2026-10-01",
            },
            user_id=DEFAULT_CURRENT_USER_ID,
        )
    )
    asyncio.run(
        goal_repo.create(
            {
                "name": "Default Emergency Fund",
                "target_amount": 10000.0,
                "current_amount": 2500.0,
                "target_date": "2027-12-31",
                "description": "Default goal",
            },
            user_id=DEFAULT_CURRENT_USER_ID,
        )
    )

    # 2. Register primary user 'yuva' (yuva@gmail.com)
    user_yuva = asyncio.run(
        user_repo.create(
            {
                "username": "yuva",
                "email": "yuva@gmail.com",
                "password_hash": hash_password("Yuva#Secure123!"),
            }
        )
    )
    sid_yuva = "session_yuva_test_1"
    asyncio.run(
        session_repo.create_session(
            user_id=user_yuva["id"],
            session_id=sid_yuva,
            refresh_token_hash=hash_refresh_token("rf_yuva"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            remember_me=True,
        )
    )
    token_yuva = create_access_token(user_id=user_yuva["id"], session_id=sid_yuva)

    # 3. Register regular non-primary user 'charlie' (charlie@gmail.com)
    user_charlie = asyncio.run(
        user_repo.create(
            {
                "username": "charlie",
                "email": "charlie@gmail.com",
                "password_hash": hash_password("Charlie#Pass123!"),
            }
        )
    )
    sid_charlie = "session_charlie_test_1"
    asyncio.run(
        session_repo.create_session(
            user_id=user_charlie["id"],
            session_id=sid_charlie,
            refresh_token_hash=hash_refresh_token("rf_charlie"),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            remember_me=True,
        )
    )
    token_charlie = create_access_token(user_id=user_charlie["id"], session_id=sid_charlie)

    csrf_val = "csrf_token_test_123"
    client_yuva = TestClient(app, base_url="http://localhost:8000")
    client_yuva.cookies.set("access_token", token_yuva)
    client_yuva.cookies.set("csrf_token", csrf_val)
    client_yuva.headers["X-CSRF-Token"] = csrf_val

    client_charlie = TestClient(app, base_url="http://localhost:8000")
    client_charlie.cookies.set("access_token", token_charlie)
    client_charlie.cookies.set("csrf_token", csrf_val)
    client_charlie.headers["X-CSRF-Token"] = csrf_val

    yield {
        "client_yuva": client_yuva,
        "client_charlie": client_charlie,
        "user_yuva": user_yuva,
        "user_charlie": user_charlie,
        "tx_repo": tx_repo,
        "budget_repo": budget_repo,
        "goal_repo": goal_repo,
    }

    app.dependency_overrides.clear()


# ==============================================================================
# TESTS
# ==============================================================================

def test_dynamic_primary_user_checks():
    settings = get_settings()
    assert settings.primary_username == "yuva"
    assert settings.primary_user_email == "yuva@gmail.com"

    # User dict matching username or email
    assert is_primary_user({"username": "yuva", "email": "other@example.com"}) is True
    assert is_primary_user({"username": "YUVA", "email": "other@example.com"}) is True
    assert is_primary_user({"username": "someone", "email": "yuva@gmail.com"}) is True
    assert is_primary_user({"username": "someone", "email": "YUVA@GMAIL.COM"}) is True

    # User dict with database flag
    assert is_primary_user({"username": "admin", "email": "admin@custom.org", "is_primary": True}) is True
    assert is_primary_user({"username": "tester", "email": "test@custom.org", "has_default_access": True}) is True

    # Non-primary user
    assert is_primary_user({"username": "charlie", "email": "charlie@gmail.com"}) is False

    # Identifiers
    assert is_primary_identifier("yuva") is True
    assert is_primary_identifier("yuva@gmail.com") is True
    assert is_primary_identifier("default_dashboard_user") is True
    assert is_primary_identifier("charlie") is False


def test_primary_user_accesses_default_dataset(primary_user_env):
    client_yuva = primary_user_env["client_yuva"]
    tx_repo = primary_user_env["tx_repo"]
    budget_repo = primary_user_env["budget_repo"]
    goal_repo = primary_user_env["goal_repo"]

    # Yuva accesses transactions -> sees the default user's seeded transactions!
    tx_resp = client_yuva.get("/api/v1/transactions")
    assert tx_resp.status_code == 200
    tx_data = tx_resp.json()
    assert tx_data["total"] == 2
    assert {item["description"] for item in tx_data["items"]} == {
        "Default User Salary",
        "Default User Groceries",
    }

    # Yuva accesses budgets -> sees the default user's seeded budget!
    b_resp = client_yuva.get("/api/v1/budgets")
    assert b_resp.status_code == 200
    b_data = b_resp.json()
    assert b_data["total"] == 1
    assert b_data["items"][0]["name"] == "Default Monthly Food"

    # Yuva accesses goals -> sees the default user's seeded goal!
    g_resp = client_yuva.get("/api/v1/financial-goals")
    assert g_resp.status_code == 200
    g_data = g_resp.json()
    assert g_data["total"] == 1
    assert g_data["items"][0]["name"] == "Default Emergency Fund"

    # CRITICAL CONSTRAINT VERIFICATION:
    # Ensure default user records in the repository were NOT changed or deleted
    for doc in tx_repo.documents.values():
        assert doc["user_id"] == DEFAULT_CURRENT_USER_ID
    for doc in budget_repo.documents.values():
        assert doc["user_id"] == DEFAULT_CURRENT_USER_ID
    for doc in goal_repo.documents.values():
        assert doc["user_id"] == DEFAULT_CURRENT_USER_ID


def test_regular_user_cannot_access_default_dataset(primary_user_env):
    client_charlie = primary_user_env["client_charlie"]

    # Charlie is a regular user -> sees 0 transactions
    tx_resp = client_charlie.get("/api/v1/transactions")
    assert tx_resp.status_code == 200
    assert tx_resp.json()["total"] == 0

    # Charlie sees 0 budgets
    b_resp = client_charlie.get("/api/v1/budgets")
    assert b_resp.status_code == 200
    assert b_resp.json()["total"] == 0

    # Charlie sees 0 goals
    g_resp = client_charlie.get("/api/v1/financial-goals")
    assert g_resp.status_code == 200
    assert g_resp.json()["total"] == 0


def test_user_scope_filter_composite_matching():
    # When user is DEFAULT_CURRENT_USER_ID or primary identifier, composite filter matches both
    scope_default = build_user_scope_filter(DEFAULT_CURRENT_USER_ID)
    assert "$or" in scope_default
    assert {"user_id": DEFAULT_CURRENT_USER_ID} in scope_default["$or"]
    assert {"user_id": {"$exists": False}} in scope_default["$or"]

    scope_yuva = build_user_scope_filter("yuva")
    assert "$or" in scope_yuva
    assert {"user_id": DEFAULT_CURRENT_USER_ID} in scope_yuva["$or"]

    # When user is non-primary
    scope_charlie = build_user_scope_filter("charlie")
    assert scope_charlie == {"user_id": "charlie"}
