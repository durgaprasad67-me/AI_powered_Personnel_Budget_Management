from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.api.v1.endpoints import (
    auth,
    budgets,
    dashboard,
    goals,
    health,
    insights,
    rag,
    reports,
    transactions,
)
from app.api.v1.endpoints.imports import router as imports_router

api_router = APIRouter(prefix="/api/v1")

# Public / unauthenticated endpoints within v1
api_router.include_router(health.router)
api_router.include_router(auth.router, prefix="/auth")

# Protected endpoints requiring authenticated user session
auth_dep = [Depends(get_current_user)]
api_router.include_router(transactions.router, dependencies=auth_dep)
api_router.include_router(dashboard.router, dependencies=auth_dep)
api_router.include_router(budgets.router, dependencies=auth_dep)
api_router.include_router(goals.router, dependencies=auth_dep)
api_router.include_router(insights.router, dependencies=auth_dep)
api_router.include_router(imports_router, dependencies=auth_dep)
api_router.include_router(rag.router, dependencies=auth_dep)
api_router.include_router(reports.router, dependencies=auth_dep)
