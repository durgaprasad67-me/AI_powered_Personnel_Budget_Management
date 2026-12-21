import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response

from app.api.v1.endpoints.auth import clear_auth_cookies
from app.core.config import get_settings
from app.core.pages import ADMIN_PAGES, PROTECTED_PAGES
from app.core.security import generate_csrf_token, verify_access_token

ALLOWED_STATIC_EXTENSIONS = {
    ".css",
    ".js",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".webp",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".otf",
}

DATA_EXTENSIONS = {
    ".csv",
    ".tsv",
    ".xlsx",
    ".xls",
    ".pdf",
    ".parquet",
    ".db",
    ".sqlite",
    ".txt",
    ".zip",
    ".tar",
    ".gz",
}


def normalize_request_path(path: str) -> str:
    """
    Normalize path before auth and routing checks:
    1. URL-decode recursively (prevents encoded traversal and bypasses)
    2. Convert backslashes and collapse multiple consecutive slashes
    3. Lowercase path
    4. Strip trailing slashes (preserves root '/')
    """
    if not path:
        return "/"
    decoded = urllib.parse.unquote(path)
    while "%" in decoded:
        prev = decoded
        decoded = urllib.parse.unquote(decoded)
        if decoded == prev:
            break
    collapsed = re.sub(r"[/\\]+", "/", decoded)
    lowered = collapsed.lower()
    clean = lowered.rstrip("/")
    return clean if clean else "/"


def sanitize_next_path(path: str | None, default: str = "/dashboard") -> str:
    """
    Accept only relative paths that start with a single '/' (prevents open redirect).
    Rejects protocol-relative ('//'), backslash ('\\'), schemes (':'), or empty values.
    """
    if not path or not isinstance(path, str):
        return default
    clean = path.strip()
    if (
        not clean.startswith("/")
        or clean.startswith("//")
        or "\\" in clean
        or ":" in clean
    ):
        return default
    return clean


PUBLIC_EXACT = {
    "/",
    "/index.html",
    "/signup",
    "/login",
    "/signin",
    "/register",
    "/forgot-password",
    "/health",
    "/api/v1/health",
    "/logout",
    "/login.html",
    "/register.html",
}

PUBLIC_AUTH_PREFIXES = (
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/refresh",
    "/api/auth/reset-password",
    "/api/auth/forgot-password",
    "/api/auth/logout",
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/refresh",
    "/api/v1/auth/reset-password",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/logout",
)


def is_path_allowlisted(path: str, environment: str) -> bool:
    """
    Check if a normalized path is in the strict public allowlist.
    Exact match on public pages; assets strictly limited to CSS, JS, images, fonts.
    """
    clean = normalize_request_path(path)

    # EXACT match for public page routes
    if clean in PUBLIC_EXACT:
        return True

    # Exact or prefix match for public auth API endpoints only
    for p in PUBLIC_AUTH_PREFIXES:
        if clean == p or clean.startswith(p + "/"):
            return True

    # Static assets: strictly CSS, JS, images, fonts from static mounts only
    is_static_mount = (
        clean.startswith("/static/")
        or clean.startswith("/css/")
        or clean.startswith("/js/")
        or clean.startswith("/assets/")
    )
    if is_static_mount:
        ext = Path(clean).suffix.lower()
        if ext in ALLOWED_STATIC_EXTENSIONS:
            return True
        # HTML or data files in static mount are NEVER allowlisted
        return False

    # Docs only if ENV=dev
    if environment.lower() == "dev":
        if clean in ("/docs", "/redoc", "/redocs", "/openapi.json"):
            return True

    return False


async def get_session_and_user_from_request(
    request: Request,
) -> tuple[bool, dict[str, Any] | None, str | None, str | None]:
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
                return (
                    False,
                    None,
                    "SESSION_EXPIRED",
                    "Session has expired. Please log in again.",
                )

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


# 1. SECURITY HEADERS MIDDLEWARE


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)

        # Basic security headers on all responses
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        path = request.url.path
        norm_path = normalize_request_path(path)
        is_dev_docs = get_settings().environment.lower() == "dev" and norm_path in (
            "/docs",
            "/docs/oauth2-redirect",
            "/redoc",
        )
        script_src = "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com"
        style_src = "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com"
        font_src = "font-src 'self' https://fonts.gstatic.com"
        img_src = "img-src 'self' data: https://cdn.jsdelivr.net"
        connect_src = "connect-src 'self'"
        worker_directive = ""
        if is_dev_docs:
            script_src += " blob:"
            style_src += " https://cdn.jsdelivr.net"
            font_src += " data:"
            img_src += " https://fastapi.tiangolo.com"
            connect_src += " blob:"
            worker_directive = " worker-src 'self' blob:;"

        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            f"{script_src}; "
            f"{style_src}; "
            f"{font_src}; "
            f"{img_src}; "
            f"{connect_src};{worker_directive}"
        )

        # Cache-Control: no-store on protected pages, HTML responses, redirects and auth responses

        is_auth_route = path.startswith("/api/auth") or path.startswith("/api/v1/auth")
        is_html_page = not path.startswith("/api/") and not (
            path.startswith("/static/")
            or path.startswith("/css/")
            or path.startswith("/js/")
            or path.startswith("/assets/")
        )
        if (
            is_auth_route
            or is_html_page
            or response.status_code in (302, 303, 307, 308, 401)
        ):
            response.headers["Cache-Control"] = (
                "no-store, no-cache, must-revalidate, max-age=0"
            )
            response.headers["Pragma"] = "no-cache"

        return response


# 2. AUTH MIDDLEWARE (DEFAULT-DENY)


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        settings = get_settings()
        path = request.url.path
        method = request.method
        norm_path = normalize_request_path(path)

        request.scope["path"] = norm_path
        request.scope["raw_path"] = norm_path.encode("latin-1")

        is_valid, user, err_code, err_msg = await get_session_and_user_from_request(
            request
        )
        if is_valid and user:
            request.state.user = user

        # 4. Logged-in users who open / or /signup or aliases are redirected to /dashboard (or sanitized next)
        if (
            is_valid
            and method == "GET"
            and norm_path
            in (
                "/",
                "/index.html",
                "/signup",
                "/login",
                "/signin",
                "/register",
                "/login.html",
                "/register.html",
            )
        ):
            next_param = request.query_params.get("next")
            dest = sanitize_next_path(next_param) if next_param else "/dashboard"
            return RedirectResponse(url=dest, status_code=303)

        # 1. Check strict public allowlist
        if is_path_allowlisted(norm_path, settings.environment):
            response = await call_next(request)
            if not is_valid and (
                request.cookies.get("access_token")
                or request.cookies.get("refresh_token")
            ):
                clear_auth_cookies(response)
            return response

        # Everything else requires a valid session
        if is_valid:
            if norm_path in ADMIN_PAGES:
                role = str((user or {}).get("role") or "user").strip().lower()
                if role != "admin":
                    accept = (request.headers.get("accept") or "").lower()
                    if "text/html" in accept:
                        return RedirectResponse(url="/dashboard", status_code=303)
                    return JSONResponse(
                        status_code=403,
                        content={
                            "success": False,
                            "error": {
                                "code": "FORBIDDEN",
                                "message": "Admin access required.",
                            },
                        },
                    )
            return await call_next(request)

        # 3. No valid session (Unauthenticated):
        ext = Path(norm_path).suffix.lower()

        # HTML file requests (direct or route): redirect 303 to Sign In and clear stale cookies
        if (
            norm_path in PROTECTED_PAGES
            or ext in (".html", ".htm")
            or norm_path.startswith("/html/")
            or norm_path.startswith("/frontend/")
        ):
            target_path = sanitize_next_path(
                norm_path + (f"?{request.url.query}" if request.url.query else "")
            )
            quoted_target = urllib.parse.quote(target_path, safe="/?&=_-")
            response = RedirectResponse(
                url=f"/login?next={quoted_target}", status_code=303
            )
            clear_auth_cookies(response)
            return response

        # Data files or data directory access: return 401 JSON
        if ext in DATA_EXTENSIONS or norm_path.startswith("/data/"):
            return JSONResponse(
                status_code=401,
                content={
                    "success": False,
                    "error": {
                        "code": "UNAUTHORIZED",
                        "message": "Authentication required to access data files.",
                    },
                },
            )

        # API routes: return 401 JSON
        is_api = norm_path.startswith("/api/")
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

        # Any other unauthenticated direct asset or unrecognized path: return 401 JSON
        return JSONResponse(
            status_code=401,
            content={
                "success": False,
                "error": {
                    "code": "UNAUTHORIZED",
                    "message": "Authentication required.",
                },
            },
        )


# 3. CSRF MIDDLEWARE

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
        if request.method == "GET" and clean_path in (
            "/",
            "/signup",
            "/login",
            "/signin",
            "/register",
        ):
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
