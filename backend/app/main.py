import sys
from pathlib import Path

# Ensure backend root is on sys.path
backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from contextlib import asynccontextmanager
from math import ceil

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import (
    ExternalServiceError,
    InvalidInputError,
    NotFoundError,
)
from app.core.middleware import (
    AuthMiddleware,
    CSRFMiddleware,
    SecurityHeadersMiddleware,
)
<<<<<<< HEAD
=======
from app.core.rag_cache import close_redis, init_redis
>>>>>>> dev
from app.db.client import close_database, get_database
from app.db.indexes import ensure_indexes
from app.integrations.gemini_key_pool import AllKeysExhausted

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    database = get_database()
    await database.command("ping")
    await ensure_indexes(database)
<<<<<<< HEAD
    yield
    await close_database()
=======
    await init_redis()
    try:
        yield
    finally:
        await close_redis()
        await close_database()
>>>>>>> dev


# Docs only accessible if ENV=dev
is_dev = settings.environment.lower() == "dev"
docs_url = "/docs" if is_dev else None
redoc_url = "/redoc" if is_dev else None
openapi_url = "/openapi.json" if is_dev else None

app = FastAPI(
    title="FinSight AI API",
    description="Personal Finance and Spending Intelligence Platform",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=docs_url,
    redoc_url=redoc_url,
    openapi_url=openapi_url,
)

# Rate limiter setup
limiter = Limiter(key_func=get_remote_address, default_limits=["300/minute"])
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# ==============================================================================
# MIDDLEWARE STACK CONFIGURATION
# Exact execution order on incoming requests:
# 1. TrustedHost
# 2. CORS (explicit origins, no "*", allow_credentials=True)
# 3. Security headers (CSP, nosniff, DENY, Referrer-Policy, Cache-Control)
# 4. Rate limit (SlowAPIMiddleware)
# 5. Auth (AuthMiddleware - default deny)
# 6. CSRF (CSRFMiddleware)
# ==============================================================================

# Starlette adds middlewares in reverse execution order:
# 6. CSRF
app.add_middleware(CSRFMiddleware)
# 5. Auth (Default-deny)
app.add_middleware(AuthMiddleware)
# 4. Rate Limiting
app.add_middleware(SlowAPIMiddleware)
# 3. Security Headers
app.add_middleware(SecurityHeadersMiddleware)
# 2. CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# 1. Trusted Host
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=settings.trusted_hosts,
)


# ==============================================================================
# EXCEPTION HANDLERS
# ==============================================================================


@app.exception_handler(AllKeysExhausted)
async def gemini_keys_exhausted_handler(request: Request, exc: AllKeysExhausted):
    retry_after = max(1, ceil(exc.retry_in))
    return JSONResponse(
        status_code=503,
        headers={"Retry-After": str(retry_after)},
        content={
            "detail": "Gemini is temporarily unavailable. Please retry later.",
            "retry_after": retry_after,
        },
    )


@app.exception_handler(NotFoundError)
async def not_found_handler(request: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict):
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content=exc.detail,
        )
    if request.url.path.startswith("/api/auth") or request.url.path.startswith(
        "/api/v1/auth"
    ):
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content={
                "success": False,
                "error": {
                    "code": "HTTP_ERROR",
                    "message": str(exc.detail),
                },
            },
        )
    return JSONResponse(
        status_code=exc.status_code,
        headers=exc.headers,
        content={"detail": exc.detail},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    errors: dict[str, str] = {}
    first_field = "non_field_errors"
    first_msg = "Invalid value"

    raw_errors = exc.errors()
    if raw_errors:
        err0 = raw_errors[0]
        loc0 = err0.get("loc", [])
        for part in reversed(loc0):
            if str(part) != "body":
                first_field = str(part)
                break
        first_msg = err0.get("msg", "Invalid value")
        if first_msg.startswith("Value error, "):
            first_msg = first_msg[len("Value error, ") :]

    for err in raw_errors:
        loc = err.get("loc", [])
        field = str(loc[-1]) if loc else "non_field_errors"
        msg = err.get("msg", "Invalid value")
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, ") :]
        errors[field] = msg

    if request.url.path.startswith("/api/auth") or request.url.path.startswith(
        "/api/v1/auth"
    ):
        return JSONResponse(
            status_code=422,
            content={
                "success": False,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": first_msg,
                    "field": first_field,
                },
            },
        )

    return JSONResponse(
        status_code=422,
        content={"detail": jsonable_encoder(exc.errors()), "errors": errors},
    )


@app.exception_handler(InvalidInputError)
async def invalid_input_handler(request: Request, exc: InvalidInputError):
    if exc.status_code == 422:
        field = exc.field or "non_field_errors"
        return JSONResponse(
            status_code=422,
            content={
                "detail": exc.detail,
                "errors": {field: exc.detail},
            },
        )
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(ExternalServiceError)
async def external_service_handler(request: Request, exc: ExternalServiceError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


# ==============================================================================
# ROUTERS
# ==============================================================================

app.include_router(health_router)
app.include_router(auth_router, prefix="/api/auth")
app.include_router(api_router)


# ==============================================================================
# STATIC ASSET MOUNTS (CSS, JS, IMAGES, ICONS, FONTS UNDER /static ONLY)
# ==============================================================================

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"
STATIC_ASSETS_DIR = STATIC_DIR / "assets"
STATIC_CSS_DIR = STATIC_DIR / "css"
STATIC_JS_DIR = STATIC_DIR / "js"

import mimetypes

mimetypes.init()
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("image/png", ".png")
mimetypes.add_type("image/jpeg", ".jpg")
mimetypes.add_type("image/svg+xml", ".svg")

# Backward compatibility aliases for direct /static/images and /static/icons pointing to assets
if STATIC_ASSETS_DIR.exists():
    images_dir = STATIC_ASSETS_DIR / "images"
    icons_dir = STATIC_ASSETS_DIR / "icons"
    if images_dir.exists():
        app.mount(
            "/static/images", StaticFiles(directory=images_dir), name="static_images"
        )
    if icons_dir.exists():
        app.mount(
            "/static/icons", StaticFiles(directory=icons_dir), name="static_icons"
        )

# Mount primary /static directory (serves /static/assets, /static/css, /static/js)
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Legacy/direct submounts for /css, /js, /assets
if STATIC_CSS_DIR.exists():
    app.mount("/css", StaticFiles(directory=STATIC_CSS_DIR), name="css")

if STATIC_JS_DIR.exists():
    app.mount("/js", StaticFiles(directory=STATIC_JS_DIR), name="js")

if STATIC_ASSETS_DIR.exists():
    app.mount("/assets", StaticFiles(directory=STATIC_ASSETS_DIR), name="assets")


# ==============================================================================
# HTML PAGE ROUTES (SERVED VIA PAGES ROUTER, PROTECTED BY AUTHMIDDLEWARE)
# ==============================================================================

from app.core.pages import pages_router

app.include_router(pages_router)
