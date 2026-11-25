from datetime import datetime, timedelta, timezone
from math import ceil
from typing import Any
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pymongo.errors import DuplicateKeyError

from app.api.deps import (
    get_current_user,
    get_session_repository,
    get_user_repository,
)
from app.core.config import get_settings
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
    remember_me: bool,
) -> None:
    settings = get_settings()

    # Access Token (HttpOnly, SameSite=Lax, Path=/)
    access_max_age = (settings.access_token_expire_minutes * 60) if remember_me else None
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        samesite="lax",
        path="/",
        secure=settings.cookie_secure,
        max_age=access_max_age,
    )

    # Refresh Token (HttpOnly, SameSite=Lax, Path=/api/auth)
    refresh_max_age = (settings.remember_me_days * 86400) if remember_me else None
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        samesite="lax",
        path="/api/auth",
        secure=settings.cookie_secure,
        max_age=refresh_max_age,
    )

    # CSRF Token (Readable by JS, SameSite=Lax, Path=/)
    csrf_max_age = (settings.remember_me_days * 86400) if remember_me else None
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        samesite="lax",
        path="/",
        secure=settings.cookie_secure,
        max_age=csrf_max_age,
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/api/auth")
    response.delete_cookie("csrf_token", path="/")


# ==============================================================================
# REGISTER
# ==============================================================================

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

    # 4. Persist user with safe duplicate key handling
    try:
        new_user = await user_repo.create(
            {
                "username": payload.username,
                "email": payload.email,
                "password_hash": pwd_hash,
            }
        )
    except DuplicateKeyError as exc:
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

    # 6. Create session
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
    access_token = create_access_token(user_id=user_id, session_id=session_id)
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
    raw_token = request.cookies.get("refresh_token") or request.headers.get("x-refresh-token")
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

@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Sign out and revoke session",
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
        refresh_token = request.cookies.get("refresh_token") or request.headers.get("x-refresh-token")
        if refresh_token:
            session = await session_repo.get_by_token_hash(hash_refresh_token(refresh_token))
            if session:
                session_id = session.get("session_id")

    if session_id:
        await session_repo.revoke_session(session_id)

    response = JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "success": True,
            "message": "Logged out successfully",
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
    summary="Get current user details (username and email only)",
)
async def get_me(
    current_user: dict[str, Any] = Depends(get_current_user),
):
    return {
        "success": True,
        "user": {
            "username": current_user["username"],
            "email": current_user["email"],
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

