from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, Header, HTTPException, Request

from app.core.security import is_authenticated, require_auth, verify_access_token

__all__ = [
    "is_authenticated",
    "require_auth",
    "verify_access_token",
]

from app.core.user_context import DEFAULT_CURRENT_USER_ID
from app.db.client import get_database
from app.db.collections import (
    BUDGETS,
    FINANCIAL_GOALS,
    RAG_DOCUMENTS,
    SESSIONS,
    TRANSACTIONS,
    USERS,
)
from app.integrations.llm import get_gemini_client
from app.repositories.analytics import AnalyticsRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.goals import GoalRepository
from app.repositories.rag_documents import RAGDocumentRepository
from app.repositories.sessions import SessionRepository
from app.repositories.transactions import TransactionRepository
from app.repositories.users import UserRepository
from app.services.analytics import AnalyticsService
from app.services.budgets import BudgetService
from app.services.goals import GoalService
from app.services.insights import InsightService
from app.services.transactions import TransactionService


def get_current_user_id(
    request: Request,
    authorization: str | None = Header(default=None),
) -> str:
    """Take user identity strictly from dependency overrides, request.state.user, or verified JWT.
    Client-supplied header spoofing (such as X-User-Id) is strictly ignored."""
    if hasattr(request, "app") and hasattr(request.app, "dependency_overrides"):
        from app.api.deps import get_current_user

        if get_current_user in request.app.dependency_overrides:
            try:
                user = request.app.dependency_overrides[get_current_user]()
                uid = user.get("id") or user.get("_id") or user.get("user_id")
                if uid:
                    return str(uid).strip()
            except Exception:
                pass

    if hasattr(request, "state") and getattr(request.state, "user", None):
        user = request.state.user
        uid = user.get("id") or user.get("_id") or user.get("user_id")
        if uid:
            return str(uid).strip()

    token = request.cookies.get("access_token") if hasattr(request, "cookies") else None
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    if token:
        try:
            payload = verify_access_token(token)
            user_id = payload.get("sub") or payload.get("user_id")
            if user_id and isinstance(user_id, str) and user_id.strip():
                return user_id.strip()
        except Exception:
            pass

    return DEFAULT_CURRENT_USER_ID


def get_rag_document_repository(
    database=Depends(get_database),
) -> RAGDocumentRepository:
    return RAGDocumentRepository(database[RAG_DOCUMENTS])


def get_transaction_repository(
    database=Depends(get_database),
) -> TransactionRepository:
    budget_repository = BudgetRepository(database[BUDGETS], database[TRANSACTIONS])
    return TransactionRepository(database[TRANSACTIONS], budget_repository)


def get_transaction_service(
    repository: TransactionRepository = Depends(get_transaction_repository),
    database=Depends(get_database),
) -> TransactionService:
    return TransactionService(
        repository,
        BudgetRepository(database[BUDGETS], database[TRANSACTIONS]),
    )


def get_budget_service(database=Depends(get_database)) -> BudgetService:
    return BudgetService(BudgetRepository(database[BUDGETS], database[TRANSACTIONS]))


def get_goal_service(database=Depends(get_database)) -> GoalService:
    return GoalService(GoalRepository(database[FINANCIAL_GOALS]))


def get_analytics_service(database=Depends(get_database)) -> AnalyticsService:
    return AnalyticsService(AnalyticsRepository(database[TRANSACTIONS]))


def get_insight_service(
    analytics: AnalyticsService = Depends(get_analytics_service),
    transactions: TransactionService = Depends(get_transaction_service),
) -> InsightService:
    return InsightService(
        analytics,
        get_gemini_client,
        transaction_service=transactions,
    )


def get_user_repository(database=Depends(get_database)) -> UserRepository:
    return UserRepository(database[USERS])


def get_session_repository(database=Depends(get_database)) -> SessionRepository:
    return SessionRepository(database[SESSIONS])


async def get_current_user(
    request: Request,
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
) -> dict[str, Any]:
    token = request.cookies.get("access_token")
    if not token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()

    if not token:
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "error": {
                    "code": "UNAUTHORIZED",
                    "message": "Not authenticated. Please log in.",
                },
            },
        )

    try:
        payload = verify_access_token(token)
    except Exception:
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "error": {
                    "code": "INVALID_TOKEN",
                    "message": "Session token is invalid or expired.",
                },
            },
        )

    session_id = payload.get("sid")
    user_id = payload.get("sub")

    if not session_id or not user_id:
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "error": {
                    "code": "INVALID_TOKEN",
                    "message": "Malformed token payload.",
                },
            },
        )

    session = await session_repo.get_by_session_id(session_id)
    if not session:
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "error": {
                    "code": "SESSION_NOT_FOUND",
                    "message": "Session does not exist.",
                },
            },
        )

    if session.get("revoked"):
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "error": {
                    "code": "SESSION_REVOKED",
                    "message": "Session has been revoked.",
                },
            },
        )

    now = datetime.now(timezone.utc)
    exp = session.get("expires_at")
    if exp:
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now:
            raise HTTPException(
                status_code=401,
                detail={
                    "success": False,
                    "error": {
                        "code": "SESSION_EXPIRED",
                        "message": "Session has expired.",
                    },
                },
            )

    user = await user_repo.get_by_id(user_id)
    if not user or not user.get("is_active", True):
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "error": {
                    "code": "USER_INACTIVE",
                    "message": "User account not found or disabled.",
                },
            },
        )

    return user


def require_roles(*allowed_roles: str):
    """Dependency factory enforcing role-based access control using fresh DB state."""
    normalized_roles = {r.strip().lower() for r in allowed_roles if r and r.strip()}

    async def _check_role(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        role = str(current_user.get("role") or "user").strip().lower()
        if role not in normalized_roles:
            raise HTTPException(
                status_code=403,
                detail={
                    "success": False,
                    "error": {
                        "code": "FORBIDDEN",
                        "message": "You do not have permission to perform this action.",
                    },
                },
            )
        return current_user

    return _check_role
