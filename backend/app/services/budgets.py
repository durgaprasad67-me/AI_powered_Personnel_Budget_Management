from datetime import date as Date
from typing import Any

from app.core.exceptions import InvalidInputError, NotFoundError
from app.core.user_context import DEFAULT_CURRENT_USER_ID
from app.repositories.budgets import BudgetRepository, period_end
from app.schemas.budgets import BudgetCreate, BudgetProgress, BudgetUpdate


class BudgetService:
    def __init__(self, repository: BudgetRepository):
        self.repository = repository

    async def _validate_allocation_plan(
        self,
        budget: dict[str, Any],
        *,
        exclude_budget_id: str | None = None,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> None:
        conflict = await self.repository.allocation_conflict(
            budget,
            exclude_budget_id=exclude_budget_id,
            user_id=user_id,
        )
        if conflict is None:
            return
        details = ", ".join(
            f"{item['name']} ({item['amount']:,.2f})" for item in conflict["budgets"]
        )
        raise InvalidInputError(
            "Budget plan conflict: the All transaction types budget "
            f"({conflict['limit']:,.2f}) is lower than the active "
            f"allocations ({conflict['allocated']:,.2f}). "
            f"Review these budgets: {details}."
        )

    async def create(
        self,
        budget: BudgetCreate,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any]:
        document = budget.model_dump(mode="json")
        document["user_id"] = user_id
        await self._validate_allocation_plan(document, user_id=user_id)
        saved = await self.repository.create(document, user_id=user_id)
        if saved is None:
            raise RuntimeError("Unable to retrieve the created budget.")
        return saved

    async def list(
        self,
        *,
        limit: int,
        skip: int,
<<<<<<< HEAD
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any]:
        items, total = await self.repository.list(
            limit=limit, skip=skip, user_id=user_id
=======
        month: str | None = None,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any]:
        items, total = await self.repository.list(
            limit=limit, skip=skip, month=month, user_id=user_id
>>>>>>> dev
        )
        return {"items": items, "total": total, "limit": limit, "skip": skip}

    async def get(
        self,
        budget_id: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any]:
        if self.repository.parse_id(budget_id) is None:
            raise InvalidInputError("Invalid budget ID.", status_code=400)
        budget = await self.repository.get(budget_id, user_id=user_id)
        if budget is None:
            raise NotFoundError("Budget not found.")
        return budget

    async def update(
        self,
        budget_id: str,
        updates: BudgetUpdate,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any]:
        changes = updates.model_dump(mode="json", exclude_unset=True)
        if not changes:
            raise InvalidInputError("No changes provided.", status_code=400)

        current = await self.get(budget_id, user_id=user_id)
        merged = {**current, **changes}
        start_date = Date.fromisoformat(merged["start_date"])
        end_date = (
            Date.fromisoformat(merged["end_date"]) if merged.get("end_date") else None
        )
        if end_date is not None and end_date < start_date:
            raise InvalidInputError("end_date must be on or after start_date.")

        await self._validate_allocation_plan(
            merged,
            exclude_budget_id=budget_id,
            user_id=user_id,
        )
        updated = await self.repository.update(budget_id, changes, user_id=user_id)
        if updated is None:
            raise NotFoundError("Budget not found.")
        return updated

    async def delete(
        self,
        budget_id: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> None:
        await self.get(budget_id, user_id=user_id)
        if not await self.repository.delete(budget_id, user_id=user_id):
            raise NotFoundError("Budget not found.")

    async def progress(
        self,
        budget_id: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> BudgetProgress:
        budget = await self.get(budget_id, user_id=user_id)
        start_date = budget["start_date"]
        end_date = budget.get("end_date")
        if end_date is None:
            end_date = period_end(Date.fromisoformat(start_date)).isoformat()

        spent_amount = await self.repository.spent_amount(
            start_date=start_date,
            end_date=end_date,
            category=budget.get("category"),
            transaction_type=budget.get("transaction_type", "expense"),
            user_id=user_id,
        )
        budget_amount = float(budget["amount"])
        return BudgetProgress(
            budget_id=budget_id,
            budget_amount=budget_amount,
            spent_amount=spent_amount,
            remaining_amount=round(budget_amount - spent_amount, 2),
            percentage_used=round(spent_amount / budget_amount * 100, 2),
            is_over_budget=spent_amount > budget_amount,
        )
