from __future__ import annotations

from typing import Any

from app.core.config import get_settings

DEFAULT_CURRENT_USER_ID = "default_dashboard_user"

# In-memory registry of resolved primary user ObjectIds / IDs
_PRIMARY_USER_IDS: set[str] = set()

# In-memory registry of resolved default user ObjectIds / IDs (such as seed_user ID 6b058936543f2c2e39877c24)
_DEFAULT_USER_IDS: set[str] = {DEFAULT_CURRENT_USER_ID}


def register_primary_user_id(user_id: str | None) -> None:
    """Register a user ID as belonging to the primary user."""
    if user_id and isinstance(user_id, str):
        _PRIMARY_USER_IDS.add(user_id.strip())


def register_default_user_id(user_id: str | None) -> None:
    """Register a user ID as belonging to the default test/seed dataset."""
    if user_id and isinstance(user_id, str):
        _DEFAULT_USER_IDS.add(user_id.strip())


def get_all_default_user_ids() -> set[str]:
    """Return all known IDs associated with the default/seed test dataset."""
    settings = get_settings()
    default_id = (settings.default_user_id or "").strip()
    ids = set(_DEFAULT_USER_IDS)
    if default_id:
        ids.add(default_id)
    return ids


def is_primary_user(user: dict[str, Any] | None) -> bool:
    """Check dynamically if a user dict represents the primary testing/dashboard user.

    Resolution checks:
    1. Explicit document flag `is_primary: True` or `has_default_access: True` in MongoDB.
    2. Dynamic setting `primary_username` (configurable via PRIMARY_USERNAME env).
    3. Dynamic setting `primary_user_email` (configurable via PRIMARY_USER_EMAIL env).
    """
    if not user or not isinstance(user, dict):
        return False

    settings = get_settings()
    username = (user.get("username_lower") or user.get("username") or "").strip().lower()
    email = (user.get("email") or "").strip().lower()

    primary_username = (settings.primary_username or "").strip().lower()
    primary_email = (settings.primary_user_email or "").strip().lower()
    default_username = (settings.default_username or "").strip().lower()
    default_email = (settings.default_user_email or "").strip().lower()

    # If this is the default seed user, register its ID
    if (default_username and username == default_username) or (default_email and email == default_email):
        uid = user.get("id") or user.get("_id") or user.get("user_id")
        if uid:
            register_default_user_id(str(uid))

    is_primary = bool(
        user.get("is_primary") is True
        or user.get("has_default_access") is True
        or (primary_username and username == primary_username)
        or (primary_email and email == primary_email)
    )

    if is_primary:
        uid = user.get("id") or user.get("_id") or user.get("user_id")
        if uid:
            register_primary_user_id(str(uid))

    return is_primary


def is_primary_identifier(identifier: str | None) -> bool:
    """Check dynamically if a string identifier (username, email, or id) represents the primary or default user."""
    if not identifier or not isinstance(identifier, str):
        return False

    clean = identifier.strip().lower()
    settings = get_settings()
    default_id = (settings.default_user_id or "").strip().lower()
    default_username = (settings.default_username or "").strip().lower()
    default_email = (settings.default_user_email or "").strip().lower()

    if (
        clean == DEFAULT_CURRENT_USER_ID.lower()
        or (default_id and clean == default_id)
        or identifier.strip() in _PRIMARY_USER_IDS
        or identifier.strip() in _DEFAULT_USER_IDS
    ):
        return True

    primary_username = (settings.primary_username or "").strip().lower()
    primary_email = (settings.primary_user_email or "").strip().lower()

    if primary_username and clean == primary_username:
        return True
    if primary_email and clean == primary_email:
        return True
    if default_username and clean == default_username:
        return True
    if default_email and clean == default_email:
        return True

    return False


def get_effective_user_id(user_or_id: Any) -> str:
    """Map primary user or identifier to DEFAULT_CURRENT_USER_ID for full access to initial test dataset."""
    if isinstance(user_or_id, dict):
        if is_primary_user(user_or_id):
            return DEFAULT_CURRENT_USER_ID
        uid = user_or_id.get("id") or user_or_id.get("_id") or user_or_id.get("user_id")
        return str(uid).strip() if uid else DEFAULT_CURRENT_USER_ID

    if isinstance(user_or_id, str):
        if is_primary_identifier(user_or_id):
            return DEFAULT_CURRENT_USER_ID
        return user_or_id.strip()

    return DEFAULT_CURRENT_USER_ID


def build_user_scope_filter(user_id: str) -> dict[str, Any]:
    """Return MongoDB query filter for scoping documents by user_id.

    Primary/default users match documents with DEFAULT_CURRENT_USER_ID,
    default test user IDs (such as seed_user 6b058936543f2c2e39877c24),
    untagged legacy documents, as well as the user's specific id.
    """
    clean_id = (user_id or "").strip()
    if not clean_id:
        raise ValueError("user_id is required.")

    default_ids = get_all_default_user_ids()

    if (
        clean_id == DEFAULT_CURRENT_USER_ID
        or clean_id in default_ids
        or is_primary_identifier(clean_id)
    ):
        clauses: list[dict[str, Any]] = [
            {"user_id": DEFAULT_CURRENT_USER_ID},
            {"user_id": {"$exists": False}},
        ]
        for def_id in default_ids:
            if def_id and def_id != DEFAULT_CURRENT_USER_ID:
                clauses.append({"user_id": def_id})
        existing_ids = {c["user_id"] for c in clauses if "user_id" in c and isinstance(c["user_id"], str)}
        if clean_id not in existing_ids:
            clauses.append({"user_id": clean_id})
        return {"$or": clauses}

    return {"user_id": clean_id}
