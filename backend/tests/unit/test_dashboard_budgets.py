from datetime import date

<<<<<<< HEAD
from app.api.v1.endpoints.dashboard import _active_budget_roots
=======
from app.api.deps import get_budget_service, get_current_user
from app.api.v1.endpoints.dashboard import _active_budget_roots
from app.main import app
from app.repositories.budgets import budget_overlaps_month, month_overlap_query
from app.services.budgets import BudgetService
from fastapi.testclient import TestClient
from tests.fakes import FakeBudgetRepository
>>>>>>> dev


def test_dashboard_counts_active_parent_allocation_once():
    global_budget = {
        "start_date": "2026-10-01",
        "period": "monthly",
        "amount": 1000,
        "transaction_type": "all",
        "category": None,
    }
    food_allocation = {
        "start_date": "2026-10-01",
        "period": "monthly",
        "amount": 400,
        "transaction_type": "expense",
        "category": "food",
    }
    future_budget = {
        "start_date": "2026-12-01",
        "period": "monthly",
        "amount": 250,
        "transaction_type": "expense",
        "category": "transport",
    }

    roots = _active_budget_roots(
        [global_budget, food_allocation, future_budget],
        date(2026, 10, 1),
        date(2026, 10, 31),
    )

    assert roots == [global_budget]
<<<<<<< HEAD
=======


def test_budget_month_overlap_helpers_and_query_shape():
    nov_budget = {"start_date": "2026-11-05", "end_date": None}
    dec_budget = {"start_date": "2026-12-01", "end_date": None}
    spanning_budget = {"start_date": "2026-11-20", "end_date": "2026-12-10"}
    jan_budget = {"start_date": "2027-01-01", "end_date": None}

    assert budget_overlaps_month(nov_budget, "2026-12") is False
    assert budget_overlaps_month(dec_budget, "2026-12") is True
    assert budget_overlaps_month(spanning_budget, "2026-12") is True
    assert budget_overlaps_month(jan_budget, "2026-12") is False

    query = month_overlap_query("2026-12")
    assert query == {
        "start_date": {"$lte": "2026-12-31"},
        "$or": [
            {"end_date": {"$gte": "2026-12-01"}},
            {"end_date": None, "start_date": {"$gte": "2026-12-01"}},
        ],
    }


def test_list_budgets_month_filter_returns_only_matching_month():
    repo = FakeBudgetRepository(
        [
            {
                "id": "507f1f77bcf86cd799439011",
                "user_id": "local_user",
                "name": "Past Nov Budget",
                "category": "food",
                "transaction_type": "expense",
                "amount": 5000,
                "start_date": "2026-11-01",
                "end_date": None,
            },
            {
                "id": "507f1f77bcf86cd799439012",
                "user_id": "local_user",
                "name": "Current Dec Budget",
                "category": "groceries",
                "transaction_type": "expense",
                "amount": 8000,
                "start_date": "2026-12-01",
                "end_date": None,
            },
            {
                "id": "507f1f77bcf86cd799439013",
                "user_id": "local_user",
                "name": "Spanning Budget",
                "category": "bills",
                "transaction_type": "expense",
                "amount": 3000,
                "start_date": "2026-11-25",
                "end_date": "2026-12-05",
            },
            {
                "id": "507f1f77bcf86cd799439014",
                "user_id": "local_user",
                "name": "Future Jan Budget",
                "category": "travel",
                "transaction_type": "expense",
                "amount": 4000,
                "start_date": "2027-01-01",
                "end_date": None,
            },
        ]
    )
    app.dependency_overrides[get_budget_service] = lambda: BudgetService(repo)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "local_user",
        "username": "local_user",
        "email": "local_user@example.com",
    }
    try:
        client = TestClient(app)
        res = client.get("/api/v1/budgets?month=2026-12")
        assert res.status_code == 200
        data = res.json()
        assert data["total"] == 2
        assert {item["category"] for item in data["items"]} == {"groceries", "bills"}

        bad = client.get("/api/v1/budgets?month=2026-13")
        assert bad.status_code == 422
    finally:
        app.dependency_overrides.clear()
>>>>>>> dev
