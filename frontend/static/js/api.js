/**
 * FinSight AI - Secure HTTP API Client
 * - credentials: "include" on every request
 * - Automatically attaches X-CSRF-Token header on mutating requests
 * - Intercepts 401 Unauthorized responses to clear UI and redirect to /login with "Session expired"
 */
(function (global) {
  "use strict";

  const API_BASE_URL = "";

  /**
   * Helper to parse cookies from document.cookie
   */
  function getCookie(name) {
    if (typeof document === "undefined") return null;
    const match = document.cookie.match(new RegExp("(^|;\\s*)(" + name + ")=([^;]*)"));
    return match ? decodeURIComponent(match[3]) : null;
  }

  /**
   * Handle 401 Unauthorized by clearing UI and redirecting to /
   */
  function handleUnauthorized() {
    try {
      // Clear any stored user state or caches
      sessionStorage.removeItem("finsight_user");
      localStorage.removeItem("finsight_user_cache");
      sessionStorage.setItem("auth_expired_banner", "Session expired. Please log in again.");
    } catch (_) {}

    const currentPath = window.location.pathname;
    const isAuthPage = currentPath === "/" ||
                       currentPath === "" ||
                       currentPath.endsWith("/signup") ||
                       currentPath.endsWith("/login") ||
                       currentPath.endsWith("/signin") ||
                       currentPath.endsWith("/register") ||
                       currentPath.endsWith("/forgot-password");

    if (!isAuthPage) {
      const nextParam = encodeURIComponent(window.location.pathname + window.location.search);
      window.location.href = `/?next=${nextParam}`;
    }
  }

  /**
   * Unified fetch wrapper
   */
  async function apiFetch(endpoint, options = {}) {
    const opts = { ...options };
    const method = (opts.method || "GET").toUpperCase();

    // Ensure credentials: "include" for HttpOnly cookies
    opts.credentials = "include";

    const headers = new Headers(opts.headers || {});

    // Attach CSRF token on mutating methods
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      const csrfToken = getCookie("csrf_token");
      if (csrfToken && !headers.has("X-CSRF-Token")) {
        headers.set("X-CSRF-Token", csrfToken);
      }
      if (!headers.has("Content-Type") && !(opts.body instanceof FormData)) {
        headers.set("Content-Type", "application/json");
      }
    }

    opts.headers = headers;

    // Resolve URL
    let url = endpoint;
    if (!url.startsWith("http://") && !url.startsWith("https://")) {
      if (!url.startsWith("/")) {
        url = "/" + url;
      }
      url = API_BASE_URL + url;
    }

    let response;
    try {
      response = await fetch(url, opts);
    } catch (networkError) {
      throw {
        networkError: true,
        message: `Network error connecting to ${url}. Please check your connection.`,
        originalError: networkError
      };
    }

    // Intercept 401 Unauthorized
    if (response.status === 401) {
      handleUnauthorized();
    }

    return response;
  }

  /**
   * JSON helper returning parsed data or structured error
   */
  async function apiRequest(endpoint, options = {}) {
    const res = await apiFetch(endpoint, options);
    let data;
    try {
      data = await res.json();
    } catch (_) {
      data = { rawText: await res.text().catch(() => "") };
    }

    if (!res.ok) {
      const errObj = (data && data.error) ? data.error : {
        code: `HTTP_${res.status}`,
        message: data?.detail || (typeof data === "string" ? data : res.statusText || "Request failed.")
      };
      const error = new Error(errObj.message || "Request failed.");
      error.status = res.status;
      error.code = errObj.code;
      error.field = errObj.field;
      error.details = data;
      throw error;
    }

    return data;
  }

  /**
   * Dynamically hydrate user profile from MongoDB (/api/auth/me) across all frontend pages
   */
  function syncUserProfile() {
    if (typeof window === "undefined" || typeof document === "undefined") return;

    const currentPath = window.location.pathname;
    const isAuthPage = currentPath === "/" ||
                       currentPath === "" ||
                       currentPath.endsWith("/signup") ||
                       currentPath.endsWith("/login") ||
                       currentPath.endsWith("/signin") ||
                       currentPath.endsWith("/register") ||
                       currentPath.endsWith("/forgot-password");

    if (isAuthPage) return;

    // 1. Immediately apply cached username & email to avoid UI flicker
    try {
      const cachedName = localStorage.getItem("finsight_user_name");
      const cachedEmail = localStorage.getItem("finsight_user_email");
      if (cachedName) {
        document.querySelectorAll("[data-user-name]").forEach((el) => {
          el.textContent = cachedName;
        });
        document.querySelectorAll("[data-user-initial]").forEach((el) => {
          el.textContent = cachedName.charAt(0).toUpperCase();
        });
      }
      if (cachedEmail) {
        document.querySelectorAll("[data-user-email]").forEach((el) => {
          el.textContent = cachedEmail;
        });
        document.querySelectorAll(".account-sub").forEach((el) => {
          el.textContent = cachedEmail;
        });
      }
      const greetingEl = document.getElementById("greetingTitle");
      if (greetingEl && cachedName) {
        const hour = new Date().getHours();
        let greeting = "Good evening";
        if (hour < 12) greeting = "Good morning";
        else if (hour < 17) greeting = "Good afternoon";
        greetingEl.textContent = `${greeting}, ${cachedName}`;
      }
    } catch (_) {}

    // 2. Fetch latest user info from MongoDB via /api/auth/me
    fetch("/api/auth/me", { credentials: "include" })
      .then((res) => {
        if (res.status === 401) {
          handleUnauthorized();
          return null;
        }
        return res.ok ? res.json() : null;
      })
      .then((data) => {
        const user = data?.user || (data?.success && data?.data) || data;
        if (user && (user.username || user.email)) {
          const username = user.username || user.email;
          const email = user.email || "";

          try {
            localStorage.setItem("finsight_user_name", username);
            if (email) localStorage.setItem("finsight_user_email", email);
            if (user.id || user._id) localStorage.setItem("finsight_user_id", String(user.id || user._id));
          } catch (_) {}

          document.querySelectorAll("[data-user-name]").forEach((el) => {
            el.textContent = username;
          });
          document.querySelectorAll("[data-user-initial]").forEach((el) => {
            el.textContent = username.charAt(0).toUpperCase();
          });
          if (email) {
            document.querySelectorAll("[data-user-email]").forEach((el) => {
              el.textContent = email;
            });
            document.querySelectorAll(".account-sub").forEach((el) => {
              el.textContent = email;
            });
          }

          const greetingEl = document.getElementById("greetingTitle");
          if (greetingEl) {
            const hour = new Date().getHours();
            let greeting = "Good evening";
            if (hour < 12) greeting = "Good morning";
            else if (hour < 17) greeting = "Good afternoon";
            greetingEl.textContent = `${greeting}, ${username}`;
          }
        }
      })
      .catch(() => {});
  }

  const FinSightApi = {
    fetch: apiFetch,
    request: apiRequest,
    get: (url, opts) => apiRequest(url, { ...opts, method: "GET" }),
    post: (url, body, opts) => apiRequest(url, { ...opts, method: "POST", body: JSON.stringify(body) }),
    put: (url, body, opts) => apiRequest(url, { ...opts, method: "PUT", body: JSON.stringify(body) }),
    patch: (url, body, opts) => apiRequest(url, { ...opts, method: "PATCH", body: JSON.stringify(body) }),
    delete: (url, opts) => apiRequest(url, { ...opts, method: "DELETE" }),
    getCookie,
    handleUnauthorized,
    syncUserProfile
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinSightApi;
  } else {
    global.FinSightApi = FinSightApi;
    // Also attach to window.api for direct usage
    global.api = FinSightApi;
  }

  // Automatically sync user profile on non-auth pages
  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", syncUserProfile);
    } else {
      syncUserProfile();
    }
  }

})(typeof window !== "undefined" ? window : this);
