import uuid
from datetime import datetime, timedelta, timezone
from math import ceil
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.deps import (
    get_current_user,
    get_database,
    get_session_repository,
    get_user_repository,
)
from app.core.config import get_settings
from app.core.rag_cache import delete_user_cache
from app.core.security import (
    create_access_token,
    dummy_verify_password,
    generate_csrf_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_access_token,
    verify_password,
)
from app.db.collections import (
    BUDGETS,
    FINANCIAL_GOALS,
    IMPORT_STAGING,
    IMPORTS,
    RAG_DOCUMENTS,
    SESSIONS,
    TRANSACTIONS,
)
from app.repositories.sessions import SessionRepository
from app.repositories.users import UserRepository
from app.schemas.users import (
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UserMeResponse,
)

router = APIRouter(tags=["auth"])


def _set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    remember_me: bool = False,
) -> None:
    settings = get_settings()
    is_production = settings.environment.lower() in ("prod", "production")
    secure = True if is_production else settings.cookie_secure

    # Access Token (HttpOnly, SameSite=Lax, Secure only in production, Path=/, Max-Age equal to token expiry)
    access_max_age = settings.access_token_expire_minutes * 60
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        samesite="lax",
        path="/",
        secure=secure,
        max_age=access_max_age,
    )

    # Refresh Token (HttpOnly, SameSite=Lax, Path=/api/auth)
    refresh_max_age = (
        (settings.remember_me_days * 86400)
        if remember_me
        else (settings.refresh_token_expire_days * 86400)
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        samesite="lax",
        path="/api/auth",
        secure=secure,
        max_age=refresh_max_age,
    )

    # CSRF Token (Readable by JS, SameSite=Lax, Path=/)
    csrf_max_age = refresh_max_age
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        samesite="lax",
        path="/",
        secure=secure,
        max_age=csrf_max_age,
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    is_production = settings.environment.lower() in ("prod", "production")
    secure = True if is_production else settings.cookie_secure

    response.delete_cookie(
        "access_token",
        path="/",
        samesite="lax",
        secure=secure,
        httponly=True,
    )
    for p in ("/api/auth", "/api/v1/auth", "/"):
        response.delete_cookie(
            "refresh_token",
            path=p,
            samesite="lax",
            secure=secure,
            httponly=True,
        )
    response.delete_cookie(
        "csrf_token",
        path="/",
        samesite="lax",
        secure=secure,
        httponly=False,
    )


_clear_auth_cookies = clear_auth_cookies


# ==============================================================================
# REGISTER
# ==============================================================================


@router.get(
    "/register/check-availability",
    status_code=status.HTTP_200_OK,
    summary="Check whether username or email is already registered",
)
async def check_registration_availability(
    username: str | None = Query(default=None, max_length=50),
    email: str | None = Query(default=None, max_length=254),
    user_repo: UserRepository = Depends(get_user_repository),
):
    username_available: bool | None = None
    username_message: str | None = None
    email_available: bool | None = None
    email_message: str | None = None

    if username is not None:
        clean_username = username.strip()
        if clean_username:
            existing_user = await user_repo.get_by_username(clean_username)
            username_available = existing_user is None
            if not username_available:
                username_message = "This username is already taken."

    if email is not None:
        clean_email = email.strip().lower()
        if clean_email:
            existing_email = await user_repo.get_by_email(clean_email)
            email_available = existing_email is None
            if not email_available:
                email_message = "An account with this email already exists."

    return {
        "success": True,
        "username_available": username_available,
        "username_message": username_message,
        "email_available": email_available,
        "email_message": email_message,
    }


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
async def register(
    payload: RegisterRequest,
    user_repo: UserRepository = Depends(get_user_repository),
):
    # 1. Check duplicate email (case-insensitive)
    existing_by_email = await user_repo.get_by_email(payload.email)
    if existing_by_email:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "success": False,
                "error": {
                    "code": "DUPLICATE_EMAIL",
                    "message": "An account with this email already exists.",
                    "field": "email",
                },
            },
        )

    # 2. Check duplicate username (case-insensitive)
    existing_by_username = await user_repo.get_by_username(payload.username)
    if existing_by_username:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "success": False,
                "error": {
                    "code": "DUPLICATE_USERNAME",
                    "message": "This username is already taken.",
                    "field": "username",
                },
            },
        )

    # 3. Hash password using Argon2id
    pwd_hash = hash_password(payload.password)

    # 4. Persist user with safe duplicate key handling (public signup always assigns role='user')
    try:
        new_user = await user_repo.create(
            {
                "username": payload.username,
                "email": payload.email,
                "password_hash": pwd_hash,
                "role": "user",
            }
        )
    except Exception as exc:
        if exc.__class__.__name__ == "DuplicateKeyError":
            err_msg = str(exc).lower()
            if "username" in err_msg:
                return JSONResponse(
                    status_code=status.HTTP_409_CONFLICT,
                    content={
                        "success": False,
                        "error": {
                            "code": "DUPLICATE_USERNAME",
                            "message": "This username is already taken.",
                            "field": "username",
                        },
                    },
                )
            return JSONResponse(
                status_code=status.HTTP_409_CONFLICT,
                content={
                    "success": False,
                    "error": {
                        "code": "DUPLICATE_EMAIL",
                        "message": "An account with this email already exists.",
                        "field": "email",
                    },
                },
            )
        raise

    # 5. Return 201 Created without auto-login
    response = JSONResponse(
        status_code=status.HTTP_201_CREATED,
        content={
            "success": True,
            "message": "User registered successfully",
            "user": {
                "id": str(new_user["id"]),
                "username": new_user["username"],
                "email": new_user["email"],
                "role": new_user.get("role", "user"),
            },
        },
    )
    # Set initial CSRF cookie for subsequent requests
    response.set_cookie(
        key="csrf_token",
        value=generate_csrf_token(),
        httponly=False,
        samesite="lax",
        path="/",
        secure=get_settings().cookie_secure,
    )
    return response


# ==============================================================================
# LOGIN
# ==============================================================================


@router.post(
    "/login",
    status_code=status.HTTP_200_OK,
    summary="Sign in to user account",
)
async def login(
    request: Request,
    payload: LoginRequest,
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
):
    settings = get_settings()
    identifier = payload.identifier.strip()
    now = datetime.now(timezone.utc)

    # 1. Lookup user by email if contains '@', else by username_lower
    if "@" in identifier:
        user = await user_repo.get_by_email(identifier)
    else:
        user = await user_repo.get_by_username(identifier)

    # 2. User not found -> dummy Argon2 verification to prevent timing attack
    if not user:
        dummy_verify_password(payload.password)
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "success": False,
                "error": {
                    "code": "USER_NOT_FOUND",
                    "message": "We couldn't find an account with this email/username. New here? Please sign up first.",
                    "field": "identifier",
                },
            },
        )

    user_id = str(user["id"])

    if not user.get("is_active", True):
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "success": False,
                "error": {
                    "code": "USER_INACTIVE",
                    "message": "Your account has been deactivated. Please contact an administrator.",
                    "field": "identifier",
                },
            },
        )

    # 3. Check account lockout
    locked_until = user.get("locked_until") or user.get("lockout_until")
    if locked_until:
        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
        if locked_until > now:
            retry_after = max(1, int((locked_until - now).total_seconds()))
            mins = max(1, int(ceil(retry_after / 60)))
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(retry_after)},
                content={
                    "success": False,
                    "error": {
                        "code": "ACCOUNT_LOCKED",
                        "message": f"Account is temporarily locked due to too many failed attempts. Please try again in {mins} minutes.",
                        "field": "identifier",
                    },
                },
            )

    # 4. Verify password
    if not verify_password(payload.password, user["password_hash"]):
        failure_info = await user_repo.record_login_failure(
            user_id, max_attempts=5, lockout_minutes=15
        )
        if failure_info.get("locked"):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": "900"},
                content={
                    "success": False,
                    "error": {
                        "code": "ACCOUNT_LOCKED",
                        "message": "Too many failed login attempts. Account is locked for 15 minutes.",
                        "field": "password",
                    },
                },
            )
        rem = failure_info.get("remaining_attempts", 4)
        word = "attempts" if rem != 1 else "attempt"
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "success": False,
                "error": {
                    "code": "INVALID_PASSWORD",
                    "message": f"Incorrect password. You have {rem} {word} remaining before your account is locked.",
                    "field": "password",
                },
            },
        )

    # 5. Success -> reset failure counters and record login
    await user_repo.record_login_success(user_id)

    # 6a. If this browser already carries a valid session cookie, revoke it first
    existing_session_id: str | None = None
    existing_access = request.cookies.get("access_token")
    if existing_access:
        try:
            existing_payload = verify_access_token(existing_access)
            candidate_sid = existing_payload.get("sid")
            if candidate_sid:
                existing_session = await session_repo.get_by_session_id(
                    str(candidate_sid)
                )
                if existing_session and not existing_session.get("revoked"):
                    existing_session_id = str(existing_session["session_id"])
        except Exception:
            existing_session_id = None

    if not existing_session_id:
        existing_refresh = request.cookies.get("refresh_token")
        if existing_refresh:
            existing_session = await session_repo.get_by_token_hash(
                hash_refresh_token(existing_refresh)
            )
            if existing_session and not existing_session.get("revoked"):
                existing_session_id = str(existing_session["session_id"])

    if existing_session_id:
        await session_repo.revoke_session(existing_session_id)

    # 6b. Enforce max active sessions per user (revoke oldest overflow sessions)
    max_sessions = max(1, int(settings.max_active_sessions_per_user))
    active_sessions = await session_repo.get_active_sessions_for_user(user_id)
    keep_existing = max_sessions - 1
    if len(active_sessions) > keep_existing:
        for old_session in active_sessions[keep_existing:]:
            await session_repo.revoke_session(str(old_session["session_id"]))

    # 6c. Create new session
    session_id = uuid.uuid4().hex
    refresh_token = generate_refresh_token()
    refresh_token_hash = hash_refresh_token(refresh_token)

    if payload.remember_me:
        expires_at = now + timedelta(days=settings.remember_me_days)
    else:
        expires_at = now + timedelta(days=settings.refresh_token_expire_days)

    client_ip = request.client.host if request.client else ""
    user_agent = request.headers.get("user-agent", "")

    await session_repo.create_session(
        user_id=user_id,
        session_id=session_id,
        refresh_token_hash=refresh_token_hash,
        expires_at=expires_at,
        remember_me=payload.remember_me,
        ip=client_ip,
        user_agent=user_agent,
    )

    # 7. Generate access token and CSRF token
    user_role = user.get("role", "user")
    access_token = create_access_token(
        user_id=user_id,
        session_id=session_id,
        role=user_role,
    )
    csrf_token = generate_csrf_token()

    # 8. Set cookies & respond
    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "success": True,
            "message": "Login successful",
            "user": {
                "id": user_id,
                "username": user["username"],
                "email": user["email"],
                "role": user_role,
            },
        },
    )

    _set_auth_cookies(
        response=response,
        access_token=access_token,
        refresh_token=refresh_token,
        csrf_token=csrf_token,
        remember_me=payload.remember_me,
    )

    return response


# ==============================================================================
# REFRESH
# ==============================================================================


@router.post(
    "/refresh",
    status_code=status.HTTP_200_OK,
    summary="Rotate refresh token and issue new access token",
)
async def refresh_token_endpoint(
    request: Request,
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
):
    settings = get_settings()
    now = datetime.now(timezone.utc)

    # Read refresh token from cookie or header
    raw_token = request.cookies.get("refresh_token") or request.headers.get(
        "x-refresh-token"
    )
    if not raw_token:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "success": False,
                "error": {
                    "code": "MISSING_TOKEN",
                    "message": "Refresh token is missing. Please log in.",
                },
            },
        )

    token_hash = hash_refresh_token(raw_token)

    # Check for replay attack using an old rotated token
    replay_session = await session_repo.get_by_previous_token_hash(token_hash)
    if replay_session:
        # Compromised token detected -> immediately revoke the session!
        await session_repo.revoke_session(replay_session["session_id"])
        response = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "success": False,
                "error": {
                    "code": "REPLAY_DETECTED",
                    "message": "Compromised or replayed token detected. Session has been revoked. Please log in again.",
                },
            },
        )
        _clear_auth_cookies(response)
        return response

    # Find active session
    session = await session_repo.get_by_token_hash(token_hash)
    if not session:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "success": False,
                "error": {
                    "code": "INVALID_TOKEN",
                    "message": "Invalid or expired session. Please log in again.",
                },
            },
        )

    if session.get("revoked"):
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "success": False,
                "error": {
                    "code": "SESSION_REVOKED",
                    "message": "Session has been revoked.",
                },
            },
        )

    exp = session.get("expires_at")
    if exp:
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={
                    "success": False,
                    "error": {
                        "code": "SESSION_EXPIRED",
                        "message": "Session has expired. Please log in again.",
                    },
                },
            )

    user = await user_repo.get_by_id(session["user_id"])
    if not user or not user.get("is_active", True):
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "success": False,
                "error": {
                    "code": "USER_INACTIVE",
                    "message": "User account is disabled or not found.",
                },
            },
        )

    # Rotate refresh token
    new_refresh_token = generate_refresh_token()
    new_token_hash = hash_refresh_token(new_refresh_token)
    remember_me = bool(session.get("remember_me", False))

    if remember_me:
        new_expires_at = now + timedelta(days=settings.remember_me_days)
    else:
        new_expires_at = now + timedelta(days=settings.refresh_token_expire_days)

    await session_repo.rotate_refresh_token(
        session_id=session["session_id"],
        old_token_hash=token_hash,
        new_token_hash=new_token_hash,
        new_expires_at=new_expires_at,
    )

    # Create new access token and csrf token
    new_access_token = create_access_token(
        user_id=session["user_id"],
        session_id=session["session_id"],
        role=user.get("role", "user"),
    )
    new_csrf_token = generate_csrf_token()

    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "success": True,
            "message": "Token refreshed successfully",
        },
    )

    _set_auth_cookies(
        response=response,
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        csrf_token=new_csrf_token,
        remember_me=remember_me,
    )

    return response


# ==============================================================================
# LOGOUT
# ==============================================================================


@router.api_route(
    "/logout",
    methods=["GET", "POST"],
    status_code=status.HTTP_303_SEE_OTHER,
    summary="Sign out, revoke session, and redirect to Sign In",
)
async def logout(
    request: Request,
    session_repo: SessionRepository = Depends(get_session_repository),
):
    # Try finding session via access token or refresh token
    session_id = None
    access_token = request.cookies.get("access_token")
    if not access_token:
        auth_h = request.headers.get("authorization", "")
        if auth_h.lower().startswith("bearer "):
            access_token = auth_h[7:].strip()

    if access_token:
        try:
            payload = verify_access_token(access_token)
            session_id = payload.get("sid")
        except Exception:
            pass

    if not session_id:
        refresh_token = request.cookies.get("refresh_token") or request.headers.get(
            "x-refresh-token"
        )
        if refresh_token:
            session = await session_repo.get_by_token_hash(
                hash_refresh_token(refresh_token)
            )
            if session:
                session_id = session.get("session_id")

    if session_id:
        await session_repo.revoke_session(session_id)

    response = RedirectResponse(
        url="/",
        status_code=status.HTTP_303_SEE_OTHER,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
        },
    )
    _clear_auth_cookies(response)
    return response


# ==============================================================================
# CURRENT USER (ME)
# ==============================================================================


@router.get(
    "/me",
    response_model=UserMeResponse,
    status_code=status.HTTP_200_OK,
    summary="Get current user details, session timing, and activity counts",
)
async def get_me(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    database: Any = Depends(get_database),
):
    user_id = str(current_user["id"])
    settings = get_settings()

    # Calculate seconds_remaining on the active session JWT
    seconds_remaining: int | None = None
    token = request.cookies.get("access_token") if hasattr(request, "cookies") else None
    if not token and hasattr(request, "headers"):
        auth_h = request.headers.get("authorization", "")
        if auth_h.lower().startswith("bearer "):
            token = auth_h[7:].strip()

    if token:
        try:
            payload = verify_access_token(token)
            exp = payload.get("exp")
            if exp and isinstance(exp, (int, float)):
                now_ts = datetime.now(timezone.utc).timestamp()
                seconds_remaining = max(0, int(exp - now_ts))
        except Exception:
            pass

    if seconds_remaining is None:
        seconds_remaining = settings.access_token_expire_minutes * 60

    # Activity counts strictly scoped to current user_id
    tx_count = 0
    budgets_count = 0
    goals_count = 0
    last_import_date: str | None = None

    try:
        tx_count = await database[TRANSACTIONS].count_documents({"user_id": user_id})
    except Exception:
        pass

    try:
        budgets_count = await database[BUDGETS].count_documents({"user_id": user_id})
    except Exception:
        pass

    try:
        goals_count = await database[FINANCIAL_GOALS].count_documents(
            {"user_id": user_id}
        )
    except Exception:
        pass

    try:
        last_import_doc = await database[IMPORTS].find_one(
            {"user_id": user_id},
            sort=[("created_at", -1)],
        )
        if last_import_doc and last_import_doc.get("created_at"):
            raw_val = last_import_doc["created_at"]
            if isinstance(raw_val, datetime):
                if raw_val.tzinfo is None:
                    raw_val = raw_val.replace(tzinfo=timezone.utc)
                last_import_date = raw_val.isoformat()
            else:
                last_import_date = str(raw_val)
    except Exception:
        pass

    def _format_dt(dt_val: Any) -> str | None:
        if not dt_val:
            return None
        if isinstance(dt_val, datetime):
            if dt_val.tzinfo is None:
                dt_val = dt_val.replace(tzinfo=timezone.utc)
            return dt_val.isoformat()
        if isinstance(dt_val, str):
            return dt_val
        return str(dt_val)

    return {
        "success": True,
        "user": {
            "username": current_user["username"],
            "email": current_user["email"],
            "role": current_user.get("role", "user"),
            "created_at": _format_dt(current_user.get("created_at")),
            "last_login_at": _format_dt(current_user.get("last_login_at")),
            "seconds_remaining": seconds_remaining,
            "transactions_count": tx_count,
            "budgets_count": budgets_count,
            "goals_count": goals_count,
            "last_import": last_import_date,
        },
    }


# ==============================================================================
# RESET / FORGOT PASSWORD
# ==============================================================================


@router.post(
    "/reset-password",
    status_code=status.HTTP_200_OK,
    summary="Reset user password",
)
@router.post(
    "/forgot-password",
    status_code=status.HTTP_200_OK,
    summary="Reset user password (alias)",
)
async def reset_password(
    payload: ResetPasswordRequest,
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
):
    identifier = payload.identifier.strip()
    user = await user_repo.get_by_identifier(identifier)
    if not user:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={
                "success": False,
                "error": {
                    "code": "USER_NOT_FOUND",
                    "message": "We couldn't find an account with this email/username.",
                    "field": "identifier",
                },
            },
        )

    if user.get("role", "user") == "admin":
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={
                "success": False,
                "error": {
                    "code": "FORBIDDEN",
                    "message": "Admin account passwords cannot be reset via the self-service form.",
                    "field": "identifier",
                },
            },
        )

    # Hash new password with Argon2id
    new_pwd_hash = hash_password(payload.new_password)
    user_id = str(user["id"])
    success = await user_repo.update_password(user_id, new_pwd_hash)
    if not success:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "success": False,
                "error": {
                    "code": "UPDATE_FAILED",
                    "message": "Failed to update password. Please try again.",
                },
            },
        )

    # Revoke all existing sessions for security
    await session_repo.revoke_all_for_user(user_id)

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "success": True,
            "message": "Password reset successfully! Please sign in with your new password.",
        },
    )


# ==============================================================================
# 5. DELETE ACCOUNT
# ==============================================================================


USER_SCOPED_COLLECTIONS = (
    TRANSACTIONS,
    BUDGETS,
    FINANCIAL_GOALS,
    IMPORTS,
    IMPORT_STAGING,
    RAG_DOCUMENTS,
    SESSIONS,
    "password_reset_tokens",
)


async def delete_user_and_data(
    user_id: str,
    database: Any,
    user_repo: UserRepository,
    session_repo: SessionRepository,
) -> dict[str, Any]:
    """Delete a user account, its sessions, scoped collection docs, and cache."""
    clean_uid = str(user_id).strip()
    deleted_counts: dict[str, int] = {}

    for coll_name in USER_SCOPED_COLLECTIONS:
        try:
            res = await database[coll_name].delete_many({"user_id": clean_uid})
            deleted_counts[coll_name] = int(getattr(res, "deleted_count", 0))
        except Exception:
            deleted_counts[coll_name] = 0

    try:
        await session_repo.revoke_all_for_user(clean_uid)
    except Exception:
        pass

    user_deleted = await user_repo.delete(clean_uid)
    await delete_user_cache(clean_uid)
    return {"user_deleted": bool(user_deleted), "collections": deleted_counts}


@router.delete(
    "/me",
    status_code=status.HTTP_200_OK,
    summary="Permanently delete current user account and all personal data",
)
@router.post(
    "/delete-account",
    status_code=status.HTTP_200_OK,
    summary="Permanently delete current user account and all personal data (alias)",
)
async def delete_account(
    request: Request,
    response: Response,
    current_user: dict[str, Any] = Depends(get_current_user),
    user_repo: UserRepository = Depends(get_user_repository),
    session_repo: SessionRepository = Depends(get_session_repository),
    database: Any = Depends(get_database),
):
    user_id = str(current_user["id"])
    settings = get_settings()

    # Prevent deleting the last active admin account
    if str(
        current_user.get("role") or "user"
    ).strip().lower() == "admin" and current_user.get("is_active", True):
        summary = await user_repo.count_users_summary()
        if summary["active_admin_count"] <= 1:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "success": False,
                    "error": {
                        "code": "LAST_ADMIN",
                        "message": "Cannot delete the last active admin account. Promote another admin first.",
                    },
                },
            )

    await delete_user_and_data(user_id, database, user_repo, session_repo)

    # 4. Clear all auth cookies
    is_prod = settings.environment.lower() == "production"
    for cookie_name in ("access_token", "refresh_token", "csrf_token"):
        response.delete_cookie(
            key=cookie_name,
            path="/",
            httponly=cookie_name != "csrf_token",
            secure=settings.cookie_secure or is_prod,
            samesite="lax",
        )

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "success": True,
            "message": "Account and all associated data have been permanently deleted.",
        },
    )
