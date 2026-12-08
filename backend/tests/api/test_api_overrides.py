import asyncio


def test_transaction_crud_uses_repository_override(client, overrides):
    income = client.post(
        "/api/v1/transactions",
        json={
            "amount": 1000,
            "transaction_type": "income",
            "category": "salary",
            "description": "Salary",
            "date": "2026-10-01",
        },
    )
    assert income.status_code == 201
    payload = {
        "amount": 100,
        "transaction_type": "expense",
        "category": "food",
        "description": "Lunch",
        "date": "2026-10-23",
    }

    created = client.post("/api/v1/transactions", json=payload)
    assert created.status_code == 201
    transaction_id = created.json()["id"]

    listed = client.get("/api/v1/transactions")
    assert listed.status_code == 200
    assert listed.json()["total"] == 2

    fetched = client.get(f"/api/v1/transactions/{transaction_id}")
    assert fetched.status_code == 200

    patched = client.patch(
        f"/api/v1/transactions/{transaction_id}",
        json={"amount": 125},
    )
    assert patched.status_code == 200
    assert patched.json()["amount"] == 125

    replaced = client.put(
        f"/api/v1/transactions/{transaction_id}",
        json={**payload, "amount": 200},
    )
    assert replaced.status_code == 200
    assert replaced.json()["amount"] == 200

    deleted = client.delete(f"/api/v1/transactions/{transaction_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/transactions/{transaction_id}").status_code == 404


def test_transaction_get_returns_404(client, overrides):
    assert client.get("/api/v1/transactions/999").status_code == 404


def test_budget_bad_id_returns_400(client, overrides):
    assert client.get("/api/v1/budgets/not-an-object-id").status_code == 400


def test_analytics_summary_valid_and_invalid_month(client, overrides):
    valid = client.get("/api/v1/analytics/summary", params={"month": "2026-10"})
    assert valid.status_code == 200
    assert valid.json()["month"] == "2026-10"

    invalid = client.get("/api/v1/analytics/summary", params={"month": "2026-13"})
    assert invalid.status_code == 422


def test_health_routes_use_database_override(client, overrides):
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/nonexistent_route_404").status_code == 404


def test_rag_ask_happy_path_with_service_stub(client, monkeypatch):
    monkeypatch.setattr(
        "app.api.v1.endpoints.rag.answer_with_rag",
        lambda question, k, user_id, **kwargs: asyncio.sleep(
            0,
            result={
                "question": question,
                "answer": "Use a food budget.",
                "sources": [],
            },
        ),
    )

    response = client.post(
        "/api/v1/ai/rag/ask",
        json={"question": "How can I spend less?", "k": 3},
    )
    assert response.status_code == 200
    assert response.json()["answer"] == "Use a food budget."


def test_import_happy_path_with_service_stubs(client, monkeypatch, overrides):
    monkeypatch.setattr(
        "app.api.v1.endpoints.imports.extract_transactions",
        lambda filename, content: [
            {
                "amount": 10,
                "transaction_type": "income",
                "category": "salary",
                "description": "Salary",
                "date": "2026-11-01",
            }
        ],
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.imports.insert_transactions",
        lambda transactions, repository, **kwargs: asyncio.sleep(0, result=["1"]),
    )

    response = client.post(
        "/api/v1/imports",
        files={"file": ("transactions.csv", b"amount\n10\n", "text/csv")},
    )
    assert response.status_code == 201
    assert response.json()["imported_records"] == 1
<<<<<<< HEAD
=======


def test_financial_goals_min_date_hides_past_keeps_present_and_future(
    client, overrides
):
    goals_payloads = [
        {"name": "Past Goal", "target_amount": 5000, "target_date": "2026-12-01"},
        {"name": "Today Goal", "target_amount": 6000, "target_date": "2026-12-02"},
        {"name": "Future Goal", "target_amount": 7000, "target_date": "2027-03-15"},
        {"name": "Open Goal", "target_amount": 8000, "target_date": None},
    ]
    for payload in goals_payloads:
        res = client.post("/api/v1/financial-goals", json=payload)
        assert res.status_code == 201

    all_res = client.get("/api/v1/financial-goals")
    assert all_res.status_code == 200
    assert all_res.json()["total"] == 4

    filtered_res = client.get("/api/v1/financial-goals?min_date=2026-12-02")
    assert filtered_res.status_code == 200
    data = filtered_res.json()
    assert data["total"] == 3
    assert {g["name"] for g in data["items"]} == {
        "Today Goal",
        "Future Goal",
        "Open Goal",
    }
>>>>>>> dev
