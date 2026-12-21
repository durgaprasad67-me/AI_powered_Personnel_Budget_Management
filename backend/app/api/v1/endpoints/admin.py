from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import (
    get_database,
    get_session_repository,
    get_user_repository,
    require_roles,
)
from app.core.rag_cache import clear_all_cache, get_cache_status
from app.db.collections import (
    BUDGETS,
    FINANCIAL_GOALS,
    IMPORTS,
    RAG_DOCUMENTS,
    TRANSACTIONS,
)
from app.repositories.sessions import SessionRepository
from app.repositories.users import UserRepository
from app.schemas.users import (
    AdminRoleUpdateRequest,
    AdminStatusUpdateRequest,
    AdminSystemStatsResponse,
    AdminUserListResponse,
)

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_roles("admin"))],
)


def _format_dt(value: Any) -> str | None:
    if not value:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return str(value)


def _serialize_admin_user(
    user: dict[str, Any], active_sessions: int = 0
) -> dict[str, Any]:
    return {
        "id": str(user["id"]),
        "username": user.get("username", ""),
        "email": user.get("email", ""),
        "role": user.get("role", "user"),
        "is_active": bool(user.get("is_active", True)),
        "created_at": _format_dt(user.get("created_at")),
        "last_login_at": _format_dt(user.get("last_login_at")),
        "active_sessions": int(active_sessions),
    }


def _raise_api_error(code: str, message: str, status_code: int = 400):
    raise HTTPException(
        status_code=status_code,
        detail={
            "success": False,
            "error": {
                "code": code,
                "message": message,
            },
        },
    )


async def _safe_count(database: Any, collection_name: str) -> int:
    try:
        return int(await database[collection_name].count_documents({}))
    except Exception:
        return 0


@router.get(
    "/stats",
    response_model=AdminSystemStatsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get aggregate system overview statistics (admin only)",
)
async def get_admin_stats(
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
    database: Any = Depends(get_database),
):
    user_summary = await user_repo.count_users_summary()
    active_sessions = await session_repo.count_active_sessions()
    cache_status = await get_cache_status()

    total_transactions = await _safe_count(database, TRANSACTIONS)
    total_budgets = await _safe_count(database, BUDGETS)
    total_goals = await _safe_count(database, FINANCIAL_GOALS)
    total_imports = await _safe_count(database, IMPORTS)
    total_rag_documents = await _safe_count(database, RAG_DOCUMENTS)

    return {
        "success": True,
        "stats": {
            "total_users": user_summary["total_users"],
            "active_users": user_summary["active_users"],
            "inactive_users": user_summary["inactive_users"],
            "admin_count": user_summary["admin_count"],
            "active_admin_count": user_summary["active_admin_count"],
            "regular_user_count": user_summary["regular_user_count"],
            "active_sessions": active_sessions,
            "total_transactions": total_transactions,
            "total_budgets": total_budgets,
            "total_goals": total_goals,
            "total_imports": total_imports,
            "total_rag_documents": total_rag_documents,
            "cache": cache_status,
        },
    }


@router.post(
    "/cache/clear",
    status_code=status.HTTP_200_OK,
    summary="Clear all cached RAG responses (admin only)",
)
async def clear_system_cache():
    result = await clear_all_cache()
    if not result["redis_enabled"]:
        message = "Redis cache is currently disabled."
    elif not result["connected"]:
        message = "Redis cache is unavailable."
    else:
        message = f"Cleared {result['keys_deleted']} cached key(s)."
    return {
        "success": True,
        "message": message,
        **result,
    }


@router.get(
    "/users",
    response_model=AdminUserListResponse,
    status_code=status.HTTP_200_OK,
    summary="List user accounts with metadata and session counts (admin only)",
)
async def list_admin_users(
    search: str | None = Query(default=None, max_length=100),
    role: str | None = Query(default=None, pattern="^(user|admin)$"),
    is_active: bool | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
):
    users, total = await user_repo.list_users(
        search=search,
        role=role,
        is_active=is_active,
        skip=skip,
        limit=limit,
    )
    user_ids = [str(u["id"]) for u in users]
    session_counts = await session_repo.count_active_sessions_by_user(user_ids)
    return {
        "success": True,
        "users": [
            _serialize_admin_user(u, session_counts.get(str(u["id"]), 0)) for u in users
        ],
        "total": total,
        "skip": skip,
        "limit": limit,
    }


@router.patch(
    "/users/{user_id}/role",
    status_code=status.HTTP_200_OK,
    summary="Change a user's role between 'user' and 'admin' (admin only)",
)
async def update_user_role(
    user_id: str,
    payload: AdminRoleUpdateRequest,
    current_admin: dict[str, Any] = Depends(require_roles("admin")),
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
):
    target = await user_repo.get_by_id(user_id)
    if not target:
        _raise_api_error("USER_NOT_FOUND", "User not found.", status_code=404)

    current_role = target.get("role", "user")
    if payload.role == current_role:
        counts = await session_repo.count_active_sessions_by_user([user_id])
        return {
            "success": True,
            "message": f"User already has role '{payload.role}'.",
            "user": _serialize_admin_user(target, counts.get(user_id, 0)),
        }

    if str(current_admin["id"]) == str(target["id"]) and payload.role != "admin":
        _raise_api_error(
            "SELF_DEMOTION_NOT_ALLOWED",
            "You cannot remove your own admin role.",
        )

    if (
        current_role == "admin"
        and payload.role != "admin"
        and target.get("is_active", True)
    ):
        summary = await user_repo.count_users_summary()
        if summary["active_admin_count"] <= 1:
            _raise_api_error(
                "LAST_ADMIN",
                "Cannot demote the last active admin account.",
            )

    updated = await user_repo.update_role(user_id, payload.role)
    if not updated:
        _raise_api_error("USER_NOT_FOUND", "User not found.", status_code=404)

    counts = await session_repo.count_active_sessions_by_user([user_id])
    return {
        "success": True,
        "message": f"Role updated to '{payload.role}'.",
        "user": _serialize_admin_user(updated, counts.get(user_id, 0)),
    }


@router.patch(
    "/users/{user_id}/status",
    status_code=status.HTTP_200_OK,
    summary="Activate or deactivate a user account (admin only)",
)
async def update_user_status(
    user_id: str,
    payload: AdminStatusUpdateRequest,
    current_admin: dict[str, Any] = Depends(require_roles("admin")),
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
):
    target = await user_repo.get_by_id(user_id)
    if not target:
        _raise_api_error("USER_NOT_FOUND", "User not found.", status_code=404)

    if str(current_admin["id"]) == str(target["id"]) and not payload.is_active:
        _raise_api_error(
            "SELF_DEACTIVATION_NOT_ALLOWED",
            "You cannot deactivate your own account.",
        )

    if (
        not payload.is_active
        and target.get("role", "user") == "admin"
        and target.get("is_active", True)
    ):
        summary = await user_repo.count_users_summary()
        if summary["active_admin_count"] <= 1:
            _raise_api_error(
                "LAST_ADMIN",
                "Cannot deactivate the last active admin account.",
            )

    updated = await user_repo.update_active_status(user_id, payload.is_active)
    if not updated:
        _raise_api_error("USER_NOT_FOUND", "User not found.", status_code=404)

    revoked_sessions = 0
    if not payload.is_active:
        revoked_sessions = await session_repo.revoke_all_for_user(user_id)

    counts = await session_repo.count_active_sessions_by_user([user_id])
    action_word = "activated" if payload.is_active else "deactivated"
    return {
        "success": True,
        "message": f"User account {action_word}.",
        "revoked_sessions": revoked_sessions,
        "user": _serialize_admin_user(updated, counts.get(user_id, 0)),
    }


@router.post(
    "/users/{user_id}/logout",
    status_code=status.HTTP_200_OK,
    summary="Force logout by revoking all active sessions for a user (admin only)",
)
async def force_logout_user(
    user_id: str,
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
):
    target = await user_repo.get_by_id(user_id)
    if not target:
        _raise_api_error("USER_NOT_FOUND", "User not found.", status_code=404)

    revoked_sessions = await session_repo.revoke_all_for_user(user_id)
    return {
        "success": True,
        "message": f"Revoked {revoked_sessions} active session(s).",
        "revoked_sessions": revoked_sessions,
        "user_id": str(target["id"]),
    }
