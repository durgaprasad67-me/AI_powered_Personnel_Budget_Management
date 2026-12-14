from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, RedirectResponse

pages_router = APIRouter(include_in_schema=False)

HTML_DIR = Path(__file__).resolve().parent.parent.parent.parent / "frontend" / "html"

# Real file names from frontend/html/
PUBLIC_PAGES = {
    "/": "index.html",
    "/login": "login.html",
    "/signup": "register.html",
    "/forgot-password": "forgot-password.html",
}

PROTECTED_PAGES = {
    "/dashboard": "dashboard.html",
    "/transactions": "transactions.html",
    "/budgets": "budgets.html",
    "/goals": "goals.html",
    "/insights": "insights.html",
    "/analytics": "analytics.html",
    "/reports": "reports.html",
    "/imports": "imports.html",
}

# Aliases preserving query string
ALIASES = {
    "/index.html": "/",
    "/signin": "/login",
    "/register": "/signup",
    "/login.html": "/login",
    "/register.html": "/signup",
}


def _make_page_endpoint(filename: str):
    async def endpoint(request: Request):
        return FileResponse(
            HTML_DIR / filename,
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
            },
        )

    return endpoint


def _make_alias_endpoint(target_path: str):
    async def alias_endpoint(request: Request):
        query = request.url.query
        target = f"{target_path}?{query}" if query else target_path
        return RedirectResponse(url=target, status_code=303)

    return alias_endpoint


# Register GET routes by looping over dicts
for route_path, page_file in PUBLIC_PAGES.items():
    name = (
        "root_page"
        if route_path == "/"
        else f"page_{route_path.strip('/').replace('/', '_')}"
    )
    pages_router.add_api_route(
        route_path,
        _make_page_endpoint(page_file),
        methods=["GET"],
        name=name,
    )

for route_path, page_file in PROTECTED_PAGES.items():
    pages_router.add_api_route(
        route_path,
        _make_page_endpoint(page_file),
        methods=["GET"],
        name=f"page_{route_path.strip('/').replace('/', '_')}",
    )

from app.api.v1.endpoints.auth import logout

for alias_path, target_dest in ALIASES.items():
    pages_router.add_api_route(
        alias_path,
        _make_alias_endpoint(target_dest),
        methods=["GET"],
        name=f"alias_{alias_path.strip('/').replace('/', '_').replace('.', '_')}",
    )

pages_router.add_api_route(
    "/logout",
    logout,
    methods=["GET", "POST"],
    name="logout_page",
)
