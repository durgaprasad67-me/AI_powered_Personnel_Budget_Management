from __future__ import annotations

from typing import Any

DEFAULT_CURRENT_USER_ID = "default_dashboard_user"


def build_user_scope_filter(user_id: str) -> dict[str, Any]:
    """Return MongoDB query filter for strictly scoping documents by user_id."""
    clean_id = (user_id or "").strip()
    if not clean_id:
        raise ValueError("user_id is required.")
    return {"user_id": clean_id}


def get_effective_user_id(user_or_id: Any) -> str:
    """Return the clean string user_id from a user dict or string."""
    if isinstance(user_or_id, dict):
        uid = user_or_id.get("id") or user_or_id.get("_id") or user_or_id.get("user_id")
        return str(uid).strip() if uid else DEFAULT_CURRENT_USER_ID

    if isinstance(user_or_id, str):
        return user_or_id.strip()

    return DEFAULT_CURRENT_USER_ID

