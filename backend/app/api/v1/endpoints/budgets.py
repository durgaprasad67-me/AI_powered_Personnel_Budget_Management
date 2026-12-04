from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_budget_service, get_current_user_id
<<<<<<< HEAD
=======
from app.core.rag_cache import invalidate_user_cache
>>>>>>> dev
from app.schemas.budgets import (
    BudgetCreate,
    BudgetListResponse,
    BudgetProgress,
    BudgetResponse,
    BudgetUpdate,
)
from app.schemas.common import MessageResponse
from app.services.budgets import BudgetService

router = APIRouter(prefix="/budgets", tags=["Budgets"])


@router.post("", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
async def create_budget(
    budget: BudgetCreate,
    user_id: str = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
):
<<<<<<< HEAD
    return await service.create(budget, user_id=user_id)
=======
    created = await service.create(budget, user_id=user_id)
    await invalidate_user_cache(user_id)
    return created
>>>>>>> dev


@router.get("", response_model=BudgetListResponse)
async def list_budgets(
    limit: int = Query(default=50, ge=1, le=100),
    skip: int = Query(default=0, ge=0),
<<<<<<< HEAD
    user_id: str = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
):
    return await service.list(limit=limit, skip=skip, user_id=user_id)
=======
    month: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    user_id: str = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
):
    return await service.list(limit=limit, skip=skip, month=month, user_id=user_id)
>>>>>>> dev


@router.get("/{budget_id}", response_model=BudgetResponse)
async def get_budget(
    budget_id: str,
    user_id: str = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
):
    return await service.get(budget_id, user_id=user_id)


@router.patch("/{budget_id}", response_model=BudgetResponse)
async def update_budget(
    budget_id: str,
    updates: BudgetUpdate,
    user_id: str = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
):
<<<<<<< HEAD
    return await service.update(budget_id, updates, user_id=user_id)
=======
    updated = await service.update(budget_id, updates, user_id=user_id)
    await invalidate_user_cache(user_id)
    return updated
>>>>>>> dev


@router.delete("/{budget_id}", response_model=MessageResponse)
async def delete_budget(
    budget_id: str,
    user_id: str = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
):
    await service.delete(budget_id, user_id=user_id)
<<<<<<< HEAD
=======
    await invalidate_user_cache(user_id)
>>>>>>> dev
    return {"message": "Budget deleted successfully."}


@router.get("/{budget_id}/progress", response_model=BudgetProgress)
async def get_budget_progress(
    budget_id: str,
    user_id: str = Depends(get_current_user_id),
    service: BudgetService = Depends(get_budget_service),
):
    return await service.progress(budget_id, user_id=user_id)
