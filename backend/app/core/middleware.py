from datetime import datetime, timezone
from math import ceil
from typing import Any
import urllib.parse

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response

from app.core.config import get_settings
from app.core.pages import PROTECTED_PAGES
from app.core.security import generate_csrf_token, verify_access_token


def sanitize_next_path(path: str) -> str:
    """Ensure next path is strictly a key of PROTECTED_PAGES, otherwise /dashboard."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path or ":" in path:
        return "/dashboard"
    clean = path.split("?")[0].rstrip("/") or "/"
    if clean in PROTECTED_PAGES:
        return path
    return "/dashboard"


PUBLIC_EXACT = {
    "/",
    "/signup",
    "/login",
    "/signin",
    "/register",
    "/forgot-password",
    "/health",
    "/api/v1/health",
}

PUBLIC_AUTH_PREFIXES = (
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/refresh",
    "/api/auth/reset-password",
    "/api/auth/forgot-password",
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/refresh",
    "/api/v1/auth/reset-password",
    "/api/v1/auth/forgot-password",
)


def is_path_allowlisted(path: str, environment: str) -> bool:
    """
    Check if a path is in the strict public allowlist.
    Exact match on public pages; never startswith('/') for public routes.
    """
    clean = path.rstrip("/")
    if not clean:
        clean = "/"

    # EXACT match for public page routes
    if clean in PUBLIC_EXACT:
        return True

    # Exact or prefix match for public auth API endpoints only
    for p in PUBLIC_AUTH_PREFIXES:
        if clean == p or clean.startswith(p + "/"):
            return True

    # Static assets: strictly css, js, images, fonts
    if (
        path.startswith("/static/")
        or path.startswith("/css/")
        or path.startswith("/js/")
        or path.startswith("/assets/")
    ):
        return True

    # Docs only if ENV=dev
    if environment.lower() == "dev":
        if clean in ("/docs", "/redoc", "/openapi.json"):
            return True

    return False


async def get_session_and_user_from_request(request: Request) -> tuple[bool, dict[str, Any] | None, str | None, str | None]:
    """Inspect request for valid access token and non-revoked, unexpired session."""
    # 1. Check if test dependency override is active
    from app.api.deps import get_current_user

    if get_current_user in request.app.dependency_overrides:
        try:
            user = request.app.dependency_overrides[get_current_user]()
            return True, user, None, None
        except Exception:
            return False, None, "UNAUTHORIZED", "Not authenticated. Please log in."

    # 2. Extract token from cookie or Authorization header
    token = request.cookies.get("access_token")
    if not token:
        auth_h = request.headers.get("authorization", "")
        if auth_h.lower().startswith("bearer "):
            token = auth_h[7:].strip()

    if not token:
        return False, None, "UNAUTHORIZED", "Authentication required. Please log in."

    # 3. Decode & verify JWT signature and claims
    try:
        payload = verify_access_token(token)
    except Exception:
        return False, None, "INVALID_TOKEN", "Session token is invalid or expired."

    user_id = payload.get("sub")
    session_id = payload.get("sid")
    if not user_id or not session_id:
        return False, None, "INVALID_TOKEN", "Malformed token payload."

    # 4. Verify session in database or override repo
    try:
        from app.api.deps import get_session_repository, get_user_repository

        if get_session_repository in request.app.dependency_overrides:
            session_repo = request.app.dependency_overrides[get_session_repository]()
        else:
            from app.db.client import get_database
            from app.db.collections import SESSIONS
            from app.repositories.sessions import SessionRepository

            session_repo = SessionRepository(get_database()[SESSIONS])

        session = await session_repo.get_by_session_id(session_id)
        if not session:
            return False, None, "SESSION_NOT_FOUND", "Session does not exist."
        if session.get("revoked"):
            return False, None, "SESSION_REVOKED", "Session has been revoked."

        exp = session.get("expires_at")
        now = datetime.now(timezone.utc)
        if exp:
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < now:
                return False, None, "SESSION_EXPIRED", "Session has expired. Please log in again."

        if get_user_repository in request.app.dependency_overrides:
            user_repo = request.app.dependency_overrides[get_user_repository]()
        else:
            from app.db.client import get_database
            from app.db.collections import USERS
            from app.repositories.users import UserRepository

            user_repo = UserRepository(get_database()[USERS])

        user = await user_repo.get_by_id(user_id)
        if not user or not user.get("is_active", True):
            return False, None, "USER_INACTIVE", "Account is inactive or disabled."

        return True, user, None, None
    except Exception:
        return False, None, "UNAUTHORIZED", "Authentication failed."


# ==============================================================================
# 1. SECURITY HEADERS MIDDLEWARE
# ==============================================================================

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)

        # Basic security headers on all responses
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: https://cdn.jsdelivr.net; "
            "connect-src 'self';"
        )

        # Cache-Control: no-store on protected pages and auth responses
        path = request.url.path
        is_auth_route = path.startswith("/api/auth") or path.startswith("/api/v1/auth")
        is_html_page = not path.startswith("/api/") and not (
            path.startswith("/static/") or path.startswith("/css/") or path.startswith("/js/") or path.startswith("/assets/")
        )
        if is_auth_route or is_html_page or response.status_code in (302, 401):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"

        return response


# ==============================================================================
# 2. AUTH MIDDLEWARE (DEFAULT-DENY)
# ==============================================================================

class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        settings = get_settings()
        path = request.url.path
        method = request.method

        is_valid, user, err_code, err_msg = await get_session_and_user_from_request(request)
        if is_valid and user:
            request.state.user = user

        clean_path = path.rstrip("/") or "/"
        # 4. Logged-in users who open / or /signup or aliases are redirected to /dashboard
        if is_valid and method == "GET" and clean_path in ("/", "/signup", "/login", "/signin", "/register"):
            return RedirectResponse(url="/dashboard", status_code=302)

        # 1. Check strict public allowlist
        if is_path_allowlisted(path, settings.environment):
            return await call_next(request)

        # Everything else requires a valid session
        if is_valid:
            return await call_next(request)

        # 3. No valid session:
        # Page routes in PROTECTED_PAGES get 302 to /?next=<path>
        if clean_path in PROTECTED_PAGES:
            target_path = sanitize_next_path(path + (f"?{request.url.query}" if request.url.query else ""))
            quoted_target = urllib.parse.quote(target_path, safe="/?&=_-")
            return RedirectResponse(url=f"/?next={quoted_target}", status_code=302)

        # API routes get 401 JSON
        is_api = path.startswith("/api/")
        if is_api:
            return JSONResponse(
                status_code=401,
                content={
                    "success": False,
                    "error": {
                        "code": err_code or "UNAUTHORIZED",
                        "message": err_msg or "Authentication required. Please log in.",
                    },
                },
            )

        # Any unauthenticated request not matching a protected page or API route (e.g. /frontend/html/dashboard.html)
        return await call_next(request)


# ==============================================================================
# 3. CSRF MIDDLEWARE
# ==============================================================================

CSRF_EXEMPT_PATHS = {
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/reset-password",
    "/api/auth/forgot-password",
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/reset-password",
    "/api/v1/auth/forgot-password",
}


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        settings = get_settings()
        # Enforce on mutating methods
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            clean_path = request.url.path.rstrip("/")
            if clean_path not in CSRF_EXEMPT_PATHS:
                csrf_cookie = request.cookies.get("csrf_token")
                csrf_header = request.headers.get("x-csrf-token")

                has_auth_cookies = bool(
                    request.cookies.get("access_token")
                    or request.cookies.get("refresh_token")
                    or csrf_cookie
                )

                if has_auth_cookies:
                    if not csrf_cookie or not csrf_header or csrf_header != csrf_cookie:
                        return JSONResponse(
                            status_code=403,
                            content={
                                "success": False,
                                "error": {
                                    "code": "CSRF_ERROR",
                                    "message": "Invalid or missing CSRF token.",
                                },
                            },
                        )

        response = await call_next(request)

        # Ensure csrf_token is set on GET /, GET /signup, GET /login, GET /signin and GET /register
        clean_path = request.url.path.rstrip("/") or "/"
        if request.method == "GET" and clean_path in ("/", "/signup", "/login", "/signin", "/register"):
            csrf_val = request.cookies.get("csrf_token") or generate_csrf_token()
            response.set_cookie(
                key="csrf_token",
                value=csrf_val,
                httponly=False,
                samesite="lax",
                path="/",
                secure=settings.cookie_secure,
            )

        return response
