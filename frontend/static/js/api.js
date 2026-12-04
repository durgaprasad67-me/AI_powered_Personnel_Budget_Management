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
      window.location.replace(`/?next=${nextParam}`);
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

<<<<<<< HEAD
  let _lastProfileFetchTime = 0;
  let _sessionCountdownInterval = null;
  let _remainingSeconds = 0;
=======
  const IDLE_WAIT_MS = 3 * 60 * 1000;
  const SESSION_COUNTDOWN_SECONDS = 15 * 60;
  const ACTIVE_REFRESH_INTERVAL_MS = 10 * 60 * 1000;
  const IDLE_REFRESH_COOLDOWN_MS = 15 * 1000;
  const LAST_ACTIVITY_KEY = "finsight_last_activity_at";
  const LAST_REFRESH_KEY = "finsight_last_token_refresh_at";

  let _lastProfileFetchTime = 0;
  let _sessionMonitorInterval = null;
  let _idleMonitorInitialized = false;
  let _lastActivityAt = Date.now();
  let _lastStorageWriteAt = 0;
  let _lastPointerX = null;
  let _lastPointerY = null;
  let _countdownActive = false;
  let _countdownStartedAt = 0;
  let _remainingSeconds = SESSION_COUNTDOWN_SECONDS;
  let _idleRefreshTriggered = false;
  let _isExpiringSession = false;
  let _refreshInFlight = null;
>>>>>>> dev

  function formatLocalDateTime(isoStr) {
    if (!isoStr) return "—";
    try {
      const d = new Date(isoStr);
      if (isNaN(d.getTime())) return "—";
      return new Intl.DateTimeFormat(undefined, {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
        hour12: true,
      }).format(d);
    } catch (_) {
      return "—";
    }
  }

  function formatCountdown(sec) {
    if (sec <= 0) return "00:00";
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }

  function updateElementText(id, text) {
    const el = document.getElementById(id);
    if (el) {
      const val = text != null && text !== "" ? String(text) : "—";
      el.textContent = val;
      el.setAttribute("title", val);
    }
  }

  function renderUserProfileData(user) {
    if (!user) return;
    const username = user.username || user.email || "Personal account";
    const email = user.email || "—";

    try {
      localStorage.setItem("finsight_user_name", username);
      if (user.email) localStorage.setItem("finsight_user_email", user.email);
    } catch (_) {}

    document.querySelectorAll("[data-user-name]").forEach((el) => {
      el.textContent = username;
      el.setAttribute("title", username);
    });

    const initial = [...username][0]?.toUpperCase() || "D";
    document.querySelectorAll("[data-user-initial]").forEach((el) => {
      el.textContent = initial;
    });

    document.querySelectorAll("[data-user-email]").forEach((el) => {
      el.textContent = email;
      el.setAttribute("title", email);
    });

    document.querySelectorAll(".account-sub").forEach((el) => {
      el.textContent = email;
    });

    const greetingEl = document.getElementById("greetingTitle");
    if (greetingEl) {
      const hour = new Date().getHours();
      let greeting = "Good evening";
      if (hour < 12) greeting = "Good morning";
      else if (hour < 17) greeting = "Good afternoon";
      greetingEl.textContent = `${greeting}, ${username}`;
    }

    // Detail table entries
    updateElementText("profileDetailUsername", user.username || "—");
    updateElementText("profileDetailEmail", user.email || "—");
    updateElementText("profileDetailCreatedAt", formatLocalDateTime(user.created_at));
    updateElementText("profileDetailLastLogin", formatLocalDateTime(user.last_login_at));

<<<<<<< HEAD
    // Session countdown
    if (typeof user.seconds_remaining === "number") {
      startSessionCountdown(user.seconds_remaining);
    }
  }

  function startSessionCountdown(totalSeconds) {
    _remainingSeconds = Math.max(0, Math.floor(totalSeconds));
    updateElementText("profileDetailExpiresIn", formatCountdown(_remainingSeconds));

    if (_sessionCountdownInterval) {
      clearInterval(_sessionCountdownInterval);
    }

    _sessionCountdownInterval = setInterval(() => {
      _remainingSeconds--;
      if (_remainingSeconds <= 0) {
        clearInterval(_sessionCountdownInterval);
        _sessionCountdownInterval = null;
        updateElementText("profileDetailExpiresIn", "00:00");
        try {
          sessionStorage.setItem("auth_expired_banner", "Your session has expired. Please sign in again.");
        } catch (_) {}
        window.location.href = "/?expired=1";
      } else {
        updateElementText("profileDetailExpiresIn", formatCountdown(_remainingSeconds));
      }
    }, 1000);
=======
    // Sync idle countdown display (waits 3 min after cursor stops moving, always resets to 15:00)
    if (typeof user.seconds_remaining === "number") {
      if (user.seconds_remaining >= SESSION_COUNTDOWN_SECONDS - 15) {
        setStoredTimestamp(LAST_REFRESH_KEY, Date.now());
      }
      syncIdleCountdownDisplay();
    }
  }

  function getApiBase() {
    if (
      typeof window !== "undefined" &&
      (window.location.protocol === "file:" || window.location.port === "5500" || window.location.port === "5501")
    ) {
      return "http://127.0.0.1:8000";
    }
    return "";
  }

  function getStoredTimestamp(key) {
    try {
      const raw = parseInt(localStorage.getItem(key) || "0", 10);
      if (Number.isFinite(raw) && raw > 0) return raw;
    } catch (_) {}
    return 0;
  }

  function setStoredTimestamp(key, value) {
    try {
      localStorage.setItem(key, String(value));
    } catch (_) {}
  }

  function getLatestActivityAt() {
    const now = Date.now();
    const stored = getStoredTimestamp(LAST_ACTIVITY_KEY);
    if (stored > _lastActivityAt && stored <= now + 1000) {
      _lastActivityAt = stored;
    }
    return _lastActivityAt;
  }

  async function refreshSessionQuietly(minCooldownMs = IDLE_REFRESH_COOLDOWN_MS) {
    if (_refreshInFlight) return _refreshInFlight;

    const now = Date.now();
    const lastRefresh = getStoredTimestamp(LAST_REFRESH_KEY);
    if (lastRefresh > 0 && now - lastRefresh < minCooldownMs) {
      return false;
    }

    _refreshInFlight = (async () => {
      try {
        setStoredTimestamp(LAST_REFRESH_KEY, Date.now());
        const csrfToken = getCookie("csrf_token");
        const res = await fetch(getApiBase() + "/api/auth/refresh", {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json",
            ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
          },
        });
        if (res.status === 401) {
          handleUnauthorized();
          return false;
        }
        return res.ok;
      } catch (err) {
        console.warn("Background session refresh failed:", err);
        return false;
      } finally {
        _refreshInFlight = null;
      }
    })();

    return _refreshInFlight;
  }

  function expireIdleSession() {
    if (_isExpiringSession) return;
    _isExpiringSession = true;

    if (_sessionMonitorInterval) {
      clearInterval(_sessionMonitorInterval);
      _sessionMonitorInterval = null;
    }

    updateElementText("profileDetailExpiresIn", "00:00");
    try {
      sessionStorage.setItem(
        "auth_expired_banner",
        "Your session expired after inactivity. Please sign in again."
      );
    } catch (_) {}

    const csrfToken = getCookie("csrf_token");
    fetch(getApiBase() + "/api/auth/logout", {
      method: "POST",
      credentials: "include",
      headers: {
        ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
      },
      redirect: "manual",
    })
      .catch(() => {})
      .finally(() => {
        window.location.href = "/?expired=1";
      });
  }

  function syncIdleCountdownDisplay() {
    const now = Date.now();
    const latestActivity = getLatestActivityAt();
    const idleMs = Math.max(0, now - latestActivity);

    if (idleMs < IDLE_WAIT_MS) {
      _countdownActive = false;
      _countdownStartedAt = 0;
      _idleRefreshTriggered = false;
      _remainingSeconds = SESSION_COUNTDOWN_SECONDS;

      const el = document.getElementById("profileDetailExpiresIn");
      const standingLabel = formatCountdown(SESSION_COUNTDOWN_SECONDS);
      if (el) {
        el.textContent = standingLabel;
        el.setAttribute(
          "title",
          "Paused while active — starts 15:00 countdown after 3 minutes with no cursor movement"
        );
      }

      const lastRefresh = getStoredTimestamp(LAST_REFRESH_KEY);
      if (lastRefresh > 0 && now - lastRefresh >= ACTIVE_REFRESH_INTERVAL_MS) {
        refreshSessionQuietly(ACTIVE_REFRESH_INTERVAL_MS);
      }
      return;
    }

    if (!_countdownActive) {
      _countdownActive = true;
      _countdownStartedAt = latestActivity + IDLE_WAIT_MS;
      if (!_idleRefreshTriggered) {
        _idleRefreshTriggered = true;
        refreshSessionQuietly(IDLE_REFRESH_COOLDOWN_MS);
      }
    }

    const elapsedSinceIdleStartSec = Math.max(
      0,
      Math.floor((now - _countdownStartedAt) / 1000)
    );
    _remainingSeconds = Math.max(0, SESSION_COUNTDOWN_SECONDS - elapsedSinceIdleStartSec);

    if (_remainingSeconds <= 0) {
      expireIdleSession();
      return;
    }

    const formatted = formatCountdown(_remainingSeconds);
    const el = document.getElementById("profileDetailExpiresIn");
    if (el) {
      el.textContent = formatted;
      el.setAttribute("title", `Idle session expires in ${formatted}`);
    }
  }

  function recordUserActivity(forceStorage = false) {
    const now = Date.now();
    const wasCountdownActive = _countdownActive;
    _lastActivityAt = now;

    if (wasCountdownActive) {
      _countdownActive = false;
      _countdownStartedAt = 0;
      _idleRefreshTriggered = false;
      _remainingSeconds = SESSION_COUNTDOWN_SECONDS;
    }

    if (forceStorage || wasCountdownActive || now - _lastStorageWriteAt >= 1000) {
      _lastStorageWriteAt = now;
      setStoredTimestamp(LAST_ACTIVITY_KEY, now);
    }

    if (wasCountdownActive) {
      syncIdleCountdownDisplay();
    }
  }

  function initializeIdleSessionMonitor() {
    if (_idleMonitorInitialized) {
      syncIdleCountdownDisplay();
      return;
    }
    _idleMonitorInitialized = true;

    const now = Date.now();
    _lastActivityAt = now;
    _lastStorageWriteAt = now;
    setStoredTimestamp(LAST_ACTIVITY_KEY, now);
    if (!getStoredTimestamp(LAST_REFRESH_KEY)) {
      setStoredTimestamp(LAST_REFRESH_KEY, now);
    }

    const onPointerMove = (e) => {
      if (typeof e.clientX === "number" && typeof e.clientY === "number") {
        if (_lastPointerX === null || _lastPointerY === null) {
          _lastPointerX = e.clientX;
          _lastPointerY = e.clientY;
          return;
        }
        if (e.clientX === _lastPointerX && e.clientY === _lastPointerY) {
          return;
        }
        _lastPointerX = e.clientX;
        _lastPointerY = e.clientY;
      }
      recordUserActivity(false);
    };

    const onActiveInteraction = () => recordUserActivity(true);

    window.addEventListener("mousemove", onPointerMove, { passive: true });
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("mousedown", onActiveInteraction, { passive: true });
    window.addEventListener("keydown", onActiveInteraction, { passive: true });
    window.addEventListener("touchstart", onActiveInteraction, { passive: true });
    window.addEventListener("wheel", onActiveInteraction, { passive: true });

    window.addEventListener("storage", (e) => {
      if (e.key === LAST_ACTIVITY_KEY) {
        syncIdleCountdownDisplay();
      }
    });

    if (_sessionMonitorInterval) {
      clearInterval(_sessionMonitorInterval);
    }
    _sessionMonitorInterval = setInterval(syncIdleCountdownDisplay, 500);
    syncIdleCountdownDisplay();
>>>>>>> dev
  }

  async function fetchUserProfile(isUserAction = false) {
    const now = Date.now();
    if (!isUserAction && _lastProfileFetchTime > 0 && now - _lastProfileFetchTime < 60000) {
      return;
    }

    try {
      const base = (typeof window !== "undefined" && (window.location.protocol === "file:" || window.location.port === "5500" || window.location.port === "5501")) ? "http://127.0.0.1:8000" : "";
      const res = await fetch(base + "/api/auth/me", { credentials: "include" });
      if (res.status === 401) {
        handleUnauthorized();
        return;
      }
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = await res.json();
      const user = data?.user || (data?.success && data?.data) || data;
      if (user) {
        _lastProfileFetchTime = Date.now();
        renderUserProfileData(user);
      }
    } catch (err) {
      console.warn("Could not load user profile:", err);
      updateElementText("profileDetailExpiresIn", "Unavailable");
    }
  }

  function openProfileDropdown() {
    const btn = document.getElementById("profileBtn");
    const dropdown = document.getElementById("profileDropdown");
    if (!btn || !dropdown) return;
    btn.setAttribute("aria-expanded", "true");
    btn.classList.add("active");
    dropdown.removeAttribute("hidden");
    if (typeof lucide !== "undefined" && lucide.createIcons) {
      try { lucide.createIcons(); } catch (_) {}
    }
    if (Date.now() - _lastProfileFetchTime >= 60000) {
      fetchUserProfile(true);
    }
  }

  function closeProfileDropdown(returnFocus = false) {
    const btn = document.getElementById("profileBtn");
    const dropdown = document.getElementById("profileDropdown");
    if (!btn || !dropdown) return;
    btn.setAttribute("aria-expanded", "false");
    btn.classList.remove("active");
    dropdown.setAttribute("hidden", "");
    if (returnFocus) {
      btn.focus();
    }
  }

  function toggleProfileDropdown() {
    const btn = document.getElementById("profileBtn");
    if (!btn) return;
    if (btn.getAttribute("aria-expanded") === "true") {
      closeProfileDropdown(false);
    } else {
      openProfileDropdown();
    }
  }

  function showDeleteAccountConfirmation() {
    let modal = document.getElementById("deleteAccountModal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "deleteAccountModal";
      modal.className = "delete-account-modal";
      modal.setAttribute("role", "dialog");
      modal.setAttribute("aria-modal", "true");
      modal.setAttribute("aria-labelledby", "deleteAccountTitle");
      modal.setAttribute("aria-describedby", "deleteAccountMessage");
      modal.innerHTML = `
        <div class="delete-account-card">
          <div class="delete-account-icon" aria-hidden="true">
            <svg xmlns="http://www.w3.org/2000/svg" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M3 6h18"></path>
              <path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"></path>
              <path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"></path>
              <line x1="10" y1="11" x2="10" y2="17"></line>
              <line x1="14" y1="11" x2="14" y2="17"></line>
            </svg>
          </div>
          <h2 id="deleteAccountTitle">Delete account?</h2>
          <p id="deleteAccountMessage">
            This action is permanent and cannot be undone. All your personal data, transactions, budgets, and financial goals will be permanently deleted.
          </p>
          <div class="delete-account-actions">
            <button class="delete-account-cancel" id="cancelDeleteAccountBtn" type="button">No, keep it</button>
            <button class="delete-account-confirm" id="confirmDeleteAccountBtn" type="button">Yes, delete account</button>
          </div>
        </div>
      `;
      document.body.appendChild(modal);

      modal.addEventListener("click", (e) => {
        if (e.target === modal || e.target.closest("#cancelDeleteAccountBtn")) {
          e.preventDefault();
          hideDeleteAccountConfirmation();
        }
      });

      const confirmBtn = modal.querySelector("#confirmDeleteAccountBtn");
      if (confirmBtn) {
        confirmBtn.addEventListener("click", async () => {
          confirmBtn.disabled = true;
          confirmBtn.textContent = "Deleting account...";
          try {
            const base = (typeof window !== "undefined" && (window.location.protocol === "file:" || window.location.port === "5500" || window.location.port === "5501")) ? "http://127.0.0.1:8000" : "";
            const csrfToken = getCookie("csrf_token");
            const res = await fetch(base + "/api/auth/me", {
              method: "DELETE",
              credentials: "include",
              headers: {
                "Content-Type": "application/json",
                ...(csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
              },
            });

            if (res.ok) {
              try {
                localStorage.removeItem("finsight_user_name");
                localStorage.removeItem("finsight_user_email");
                localStorage.removeItem("finsight_user_id");
                localStorage.removeItem("finsight_token");
                sessionStorage.clear();
                sessionStorage.setItem("auth_success_banner", "Your account and all associated data have been permanently deleted.");
              } catch (_) {}
              window.location.href = "/?account_deleted=1";
              return;
            } else {
              const errData = await res.json().catch(() => ({}));
              alert(errData?.error?.message || errData?.detail || "Failed to delete account. Please try again.");
              confirmBtn.disabled = false;
              confirmBtn.textContent = "Yes, delete account";
            }
          } catch (err) {
            console.error("Account deletion failed:", err);
            alert("Network error while trying to delete account. Please try again.");
            confirmBtn.disabled = false;
            confirmBtn.textContent = "Yes, delete account";
          }
        });
      }
    }

    modal.removeAttribute("hidden");
    modal.style.display = "flex";
    const cancelBtn = modal.querySelector("#cancelDeleteAccountBtn");
    if (cancelBtn) cancelBtn.focus();
  }

  function hideDeleteAccountConfirmation() {
    const modal = document.getElementById("deleteAccountModal");
    if (modal) {
      modal.setAttribute("hidden", "");
      modal.style.display = "none";
      const deleteBtn = document.getElementById("profileDeleteBtn") || document.getElementById("profileBtn");
      if (deleteBtn) deleteBtn.focus();
    }
  }

  function initializeProfileDropdown() {
    const btn = document.getElementById("profileBtn");
    const dropdown = document.getElementById("profileDropdown");

    if (btn && !btn._dropdownInitialized) {
      btn._dropdownInitialized = true;
      btn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        toggleProfileDropdown();
      });
    }

    if (dropdown && !dropdown._dropdownClickInitialized) {
      dropdown._dropdownClickInitialized = true;
      dropdown.addEventListener("click", (e) => {
        const deleteBtn = e.target.closest("#profileDeleteBtn");
        if (deleteBtn) {
          e.preventDefault();
          e.stopPropagation();
          closeProfileDropdown(false);
          showDeleteAccountConfirmation();
          return;
        }
        const logoutLink = e.target.closest("#profileLogoutBtn");
        if (logoutLink) return;
        e.stopPropagation();
      });
    }

    // Global document-level listeners to handle clicks across all pages reliably
    if (typeof document !== "undefined" && !document._profileDelegationInitialized) {
      document._profileDelegationInitialized = true;

      document.addEventListener("click", (e) => {
        const clickedDeleteBtn = e.target.closest("#profileDeleteBtn");
        if (clickedDeleteBtn) {
          e.preventDefault();
          e.stopPropagation();
          closeProfileDropdown(false);
          showDeleteAccountConfirmation();
          return;
        }

        const clickedBtn = e.target.closest("#profileBtn");
        if (clickedBtn) {
          e.preventDefault();
          e.stopPropagation();
          toggleProfileDropdown();
          return;
        }

        const currentDropdown = document.getElementById("profileDropdown");
        const currentBtn = document.getElementById("profileBtn");
        if (currentDropdown && currentBtn && currentBtn.getAttribute("aria-expanded") === "true") {
          if (!currentDropdown.contains(e.target) && !currentBtn.contains(e.target)) {
            closeProfileDropdown(false);
          }
        }
      });

      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
          const deleteModal = document.getElementById("deleteAccountModal");
          if (deleteModal && !deleteModal.hasAttribute("hidden")) {
            e.preventDefault();
            hideDeleteAccountConfirmation();
            return;
          }
          const currentBtn = document.getElementById("profileBtn");
          if (currentBtn && currentBtn.getAttribute("aria-expanded") === "true") {
            e.preventDefault();
            closeProfileDropdown(true);
          }
        }
      });

      document.addEventListener("focusin", (e) => {
        const deleteModal = document.getElementById("deleteAccountModal");
        if (deleteModal && !deleteModal.hasAttribute("hidden")) {
          return;
        }
        const currentDropdown = document.getElementById("profileDropdown");
        const currentBtn = document.getElementById("profileBtn");
        if (currentDropdown && currentBtn && currentBtn.getAttribute("aria-expanded") === "true") {
          if (!currentDropdown.contains(e.target) && !currentBtn.contains(e.target)) {
            closeProfileDropdown(false);
          }
        }
      });
    }
  }

  /**
   * Synchronize user name, email, and detailed dropdown data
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
        const initial = [...cachedName][0]?.toUpperCase() || "D";
        document.querySelectorAll("[data-user-initial]").forEach((el) => {
          el.textContent = initial;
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

<<<<<<< HEAD
    // 2. Initialize interactive dropdown controller
    initializeProfileDropdown();
=======
    // 2. Initialize interactive dropdown controller & cursor-idle session monitor
    initializeProfileDropdown();
    initializeIdleSessionMonitor();
>>>>>>> dev

    // 3. Fetch latest user info from MongoDB via /api/auth/me
    fetchUserProfile(false);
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

  // Re-run auth check on back-forward cache restoration (pageshow)
  if (typeof window !== "undefined") {
    window.addEventListener("pageshow", function (event) {
      if (event.persisted) {
        syncUserProfile();
      }
    });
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
