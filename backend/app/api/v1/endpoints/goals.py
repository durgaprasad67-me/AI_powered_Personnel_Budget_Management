<<<<<<< HEAD
from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_current_user_id, get_goal_service
=======
from datetime import date as Date

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import get_current_user_id, get_goal_service
from app.core.rag_cache import invalidate_user_cache
>>>>>>> dev
from app.schemas.common import MessageResponse
from app.schemas.goals import (
    FinancialGoalCreate,
    FinancialGoalListResponse,
    FinancialGoalProgress,
    FinancialGoalResponse,
    FinancialGoalUpdate,
)
from app.services.goals import GoalService

router = APIRouter(
    prefix="/financial-goals",
    tags=["Financial Goals"],
)


@router.post(
    "", response_model=FinancialGoalResponse, status_code=status.HTTP_201_CREATED
)
async def create_financial_goal(
    goal: FinancialGoalCreate,
    service: GoalService = Depends(get_goal_service),
    current_user_id: str = Depends(get_current_user_id),
):
<<<<<<< HEAD
    return await service.create(goal, user_id=current_user_id)
=======
    created = await service.create(goal, user_id=current_user_id)
    await invalidate_user_cache(current_user_id)
    return created
>>>>>>> dev


@router.get("", response_model=FinancialGoalListResponse)
async def list_financial_goals(
    status_filter: str | None = Query(
        default=None,
        alias="status",
        pattern="^(active|completed|paused|cancelled)$",
    ),
<<<<<<< HEAD
=======
    min_date: Date | None = Query(default=None),
>>>>>>> dev
    limit: int = Query(default=50, ge=1, le=100),
    skip: int = Query(default=0, ge=0),
    service: GoalService = Depends(get_goal_service),
    current_user_id: str = Depends(get_current_user_id),
):
    return await service.list(
        status_filter=status_filter,
<<<<<<< HEAD
=======
        min_date=min_date,
>>>>>>> dev
        limit=limit,
        skip=skip,
        user_id=current_user_id,
    )


@router.get("/{goal_id}", response_model=FinancialGoalResponse)
async def get_financial_goal(
    goal_id: str,
    service: GoalService = Depends(get_goal_service),
    current_user_id: str = Depends(get_current_user_id),
):
    return await service.get(goal_id, user_id=current_user_id)


@router.patch("/{goal_id}", response_model=FinancialGoalResponse)
async def update_financial_goal(
    goal_id: str,
    updates: FinancialGoalUpdate,
    service: GoalService = Depends(get_goal_service),
    current_user_id: str = Depends(get_current_user_id),
):
<<<<<<< HEAD
    return await service.update(goal_id, updates, user_id=current_user_id)
=======
    updated = await service.update(goal_id, updates, user_id=current_user_id)
    await invalidate_user_cache(current_user_id)
    return updated
>>>>>>> dev


@router.get("/{goal_id}/progress", response_model=FinancialGoalProgress)
async def get_financial_goal_progress(
    goal_id: str,
    service: GoalService = Depends(get_goal_service),
    current_user_id: str = Depends(get_current_user_id),
):
    return await service.progress(goal_id, user_id=current_user_id)


@router.delete("/{goal_id}", response_model=MessageResponse)
async def delete_financial_goal(
    goal_id: str,
    service: GoalService = Depends(get_goal_service),
    current_user_id: str = Depends(get_current_user_id),
):
    await service.delete(goal_id, user_id=current_user_id)
<<<<<<< HEAD
=======
    await invalidate_user_cache(current_user_id)
>>>>>>> dev
    return {"message": "Financial goal deleted successfully."}
