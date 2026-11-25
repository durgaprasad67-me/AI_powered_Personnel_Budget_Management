import base64
import json
from datetime import datetime, timezone
from typing import Any
from fastapi import Depends, Header, HTTPException, Request

from app.core.security import verify_access_token

from app.core.user_context import (
    DEFAULT_CURRENT_USER_ID,
    is_primary_identifier,
    is_primary_user,
)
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
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
) -> str:
    """Take user identity from request.state.user, cookie, X-User-Id header, or JWT Bearer token when present, fallback to default user context."""
    if hasattr(request, "state") and getattr(request.state, "user", None):
        user = request.state.user
        if is_primary_user(user):
            return DEFAULT_CURRENT_USER_ID
        uid = user.get("id") or user.get("_id") or user.get("user_id")
        if uid:
            return str(uid)
    if x_user_id and x_user_id.strip():
        clean_x = x_user_id.strip()
        if is_primary_identifier(clean_x):
            return DEFAULT_CURRENT_USER_ID
        return clean_x
    token = request.cookies.get("access_token") if hasattr(request, "cookies") else None
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if token:
        parts = token.split(".")
        if len(parts) == 3:
            try:
                padded = parts[1] + "=" * ((4 - len(parts[1]) % 4) % 4)
                payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
                user_id = payload.get("sub") or payload.get("user_id")
                if user_id and isinstance(user_id, str):
                    if is_primary_identifier(user_id):
                        return DEFAULT_CURRENT_USER_ID
                    return user_id.strip()
            except Exception:
                pass
        elif token:
            if is_primary_identifier(token):
                return DEFAULT_CURRENT_USER_ID
            return token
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


