# FinSight AI Frontend

Vanilla HTML, CSS, and JavaScript frontend served by the FastAPI application (`backend/app/core/pages.py`) and protected by `AuthMiddleware` (`backend/app/core/middleware.py`).

## Entry Point & Routing

| Route | File | Behavior |
|---|---|---|
| `/` (and `/index.html` alias) | `html/index.html` | Default public landing page when unauthenticated; redirects (`303`) to `/dashboard` when already signed in. |
| `/login` (and `/signin`, `/login.html` aliases) | `html/login.html` | Sign In page; unauthenticated requests to protected pages redirect here with `?next=<path>`. |
| `/signup` (and `/register`, `/register.html` aliases) | `html/register.html` | Account registration page. |
| `/forgot-password` | `html/forgot-password.html` | Password reset page. |
| `/dashboard`, `/transactions`, `/budgets`, `/goals`, `/insights`, `/analytics`, `/reports`, `/imports` | `html/*.html` | Protected workspace pages requiring a valid HttpOnly JWT session cookie. |

## Landing Page (`html/index.html`)

`frontend/html/index.html` uses dedicated external assets (`static/css/index.css` and `static/js/index.js`) with no build step or framework dependencies:

- **Design system:** CSS custom properties aligned with FinSight AI's navy/blue/teal palette, using `Manrope` (headings) and `DM Sans` (body) with system font fallbacks.
- **Sections:** Sticky header with mobile dropdown menu, animated Hero preview, Overview, 6 Features, 4-step How to Use guide, 4 Target User groups, About Us (mission + 3 values), 6-item FAQ accordion, Email Support (`mailto:thenepallidurgaprasad@gmail.com`), and Footer with auto-updating year plus Privacy Policy and Terms modals.
- **Accessibility:** Semantic landmarks, skip-to-content link, `:focus-visible` keyboard rings, `aria-expanded` toggles on the mobile menu and FAQ accordion, sticky-header `scroll-margin-top` offset, and `@media (prefers-reduced-motion: reduce)` support.

## Static Assets

Shared stylesheets, scripts, icons, and images live under `static/` (`css/`, `js/`, `assets/`) and are mounted at `/static`, `/css`, `/js`, and `/assets`. Direct requests to `.html` files under static mounts are blocked by `AuthMiddleware`.
