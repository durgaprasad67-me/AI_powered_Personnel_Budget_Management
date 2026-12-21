"use strict";

(function () {
  let currentAdminId = null;
  let activeAdminCount = 0;
  let lastCacheStatus = { redis_enabled: false, connected: false };
  let searchTimer = null;

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function showToast(message, type = "success") {
    if (window.FinSight && typeof window.FinSight.toast === "function") {
      window.FinSight.toast(message, type);
      return;
    }
    const toast = document.getElementById("toast");
    if (!toast) return;
    toast.textContent = message;
    toast.className = `toast show ${type}`;
    window.clearTimeout(window._adminToastTimer);
    window._adminToastTimer = window.setTimeout(() => {
      toast.classList.remove("show", "error", "success");
    }, 4500);
  }

  function formatDate(iso) {
    if (!iso) return "Never";
    const dt = new Date(iso);
    if (Number.isNaN(dt.getTime())) return String(iso);
    return dt.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function setText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = String(value);
  }

  function confirmDialog({ title, message, yesLabel = "Yes", noLabel = "No" }) {
    return new Promise((resolve) => {
      const modal = document.getElementById("adminConfirmModal");
      const titleEl = document.getElementById("adminConfirmTitle");
      const msgEl = document.getElementById("adminConfirmMessage");
      const yesBtn = document.getElementById("adminConfirmYesBtn");
      const noBtn = document.getElementById("adminConfirmNoBtn");

      if (!modal || !yesBtn || !noBtn) {
        resolve(window.confirm(message));
        return;
      }

      if (titleEl) titleEl.textContent = title;
      if (msgEl) msgEl.textContent = message;
      yesBtn.textContent = yesLabel;
      noBtn.textContent = noLabel;
      modal.hidden = false;
      if (window.lucide) window.lucide.createIcons();
      noBtn.focus();

      let settled = false;
      const cleanup = (answer) => {
        if (settled) return;
        settled = true;
        modal.hidden = true;
        yesBtn.removeEventListener("click", onYes);
        noBtn.removeEventListener("click", onNo);
        modal.removeEventListener("click", onBackdrop);
        document.removeEventListener("keydown", onKeyDown);
        resolve(answer);
      };

      const onYes = () => cleanup(true);
      const onNo = () => cleanup(false);
      const onBackdrop = (event) => {
        if (event.target === modal) cleanup(false);
      };
      const onKeyDown = (event) => {
        if (event.key === "Escape") cleanup(false);
      };

      yesBtn.addEventListener("click", onYes);
      noBtn.addEventListener("click", onNo);
      modal.addEventListener("click", onBackdrop);
      document.addEventListener("keydown", onKeyDown);
    });
  }

  async function apiRequest(path, options = {}) {
    const csrf = window.FinSightApi?.getCookie?.("csrf_token");
    const method = (options.method || "GET").toUpperCase();
    const isFormData = options.body instanceof FormData;
    const headers = {
      ...(options.body && !isFormData ? { "Content-Type": "application/json" } : {}),
      ...(["POST", "PUT", "PATCH", "DELETE"].includes(method) && csrf
        ? { "X-CSRF-Token": csrf }
        : {}),
      ...(options.headers || {}),
    };
    const res = await fetch(path, {
      credentials: "include",
      ...options,
      headers,
    });
    if (res.status === 401) {
      window.location.replace("/login?next=/admin");
      return null;
    }
    if (res.status === 403) {
      let msg = "You do not have permission to perform this action.";
      try {
        const err = await res.json();
        msg = err?.error?.message || err?.detail?.error?.message || msg;
      } catch (_) {}
      showToast(msg, "error");
      return null;
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg =
        data?.error?.message ||
        data?.detail?.error?.message ||
        data?.detail ||
        `Request failed (${res.status})`;
      throw new Error(typeof msg === "string" ? msg : "Request failed");
    }
    return data;
  }

  async function loadStats() {
    const data = await apiRequest("/api/v1/admin/stats");
    if (!data || !data.stats) return;
    const s = data.stats;
    setText("statTotalUsers", s.total_users ?? 0);
    setText("statActiveUsers", s.active_users ?? 0);
    setText("statInactiveUsers", s.inactive_users ?? 0);
    setText("statAdminCount", s.admin_count ?? 0);
    activeAdminCount = Number(s.active_admin_count ?? s.admin_count ?? 0);
    setText("statRegularUsers", s.regular_user_count ?? 0);
    setText("statActiveSessions", s.active_sessions ?? 0);
    setText("statTotalTransactions", s.total_transactions ?? 0);
    setText("statTotalBudgets", s.total_budgets ?? 0);
    setText("statTotalGoals", s.total_goals ?? 0);
    setText("statTotalImports", s.total_imports ?? 0);
    setText("statTotalRagDocs", s.total_rag_documents ?? 0);

    const badge = document.getElementById("statCacheBadge");
    const sub = document.getElementById("statCacheSub");
    const cache = s.cache || {};
    lastCacheStatus = {
      redis_enabled: Boolean(cache.redis_enabled),
      connected: Boolean(cache.connected),
    };
    if (badge && sub) {
      if (!cache.redis_enabled) {
        badge.className = "admin-badge neutral";
        badge.textContent = "Disabled";
        sub.textContent = "REDIS_ENABLED=false";
      } else if (cache.connected) {
        badge.className = "admin-badge active";
        badge.textContent = "Connected";
        sub.textContent = "Redis cache is online";
      } else {
        badge.className = "admin-badge inactive";
        badge.textContent = "Unavailable";
        sub.textContent = "Redis enabled but unreachable";
      }
    }
  }

  function renderUsers(users, total) {
    const tbody = document.getElementById("adminUsersBody");
    const summary = document.getElementById("adminUsersSummary");
    if (summary) {
      summary.textContent = `Showing ${users.length} of ${total} account${total === 1 ? "" : "s"}`;
    }
    if (!tbody) return;
    if (!users.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="admin-empty-row">No matching user accounts found.</td></tr>`;
      return;
    }

    tbody.innerHTML = users
      .map((u) => {
        const isSelf = currentAdminId && String(u.id) === String(currentAdminId);
        const initial = escapeHtml((u.username || u.email || "U").charAt(0).toUpperCase());
        const username = escapeHtml(u.username || "—");
        const email = escapeHtml(u.email || "—");
        const uid = escapeHtml(u.id);
        const role = u.role === "admin" ? "admin" : "user";
        const isActive = u.is_active !== false;
        const sessions = Number(u.active_sessions || 0);
        const blockDemote = role === "admin" && (isSelf || (isActive && activeAdminCount <= 1));
        const demoteTitle = isSelf
          ? "You cannot remove your own admin role"
          : "Cannot remove the last active admin";

        return `
          <tr data-user-id="${uid}">
            <td>
              <div class="admin-user-cell">
                <span class="admin-user-avatar ${role === "admin" ? "is-admin" : ""}">${initial}</span>
                <div>
                  <div class="admin-user-name">
                    <span>${username}</span>
                    ${isSelf ? '<span class="admin-you-tag">You</span>' : ""}
                  </div>
                  <div class="admin-user-email">${email}</div>
                </div>
              </div>
            </td>
            <td>
              <span class="admin-badge ${role}">
                ${role === "admin" ? "Admin" : "User"}
              </span>
            </td>
            <td>
              <span class="admin-badge ${isActive ? "active" : "inactive"}">
                ${isActive ? "Active" : "Disabled"}
              </span>
            </td>
            <td>${sessions}</td>
            <td>${escapeHtml(formatDate(u.last_login_at))}</td>
            <td>
              <div class="admin-row-actions">
                <button
                  type="button"
                  class="admin-row-btn ${role === "admin" ? "warn" : "primary-outline"}"
                  data-action="change-role"
                  data-user-id="${uid}"
                  data-next-role="${role === "admin" ? "user" : "admin"}"
                  ${blockDemote ? `disabled title="${demoteTitle}"` : ""}
                >
                  ${role === "admin" ? "Remove admin" : "Make admin"}
                </button>
                <button
                  type="button"
                  class="admin-row-btn ${isActive ? "danger" : "success"}"
                  data-action="toggle-status"
                  data-user-id="${uid}"
                  data-next-active="${isActive ? "false" : "true"}"
                  ${isSelf && isActive ? 'disabled title="You cannot deactivate your own account"' : ""}
                >
                  ${isActive ? "Deactivate" : "Activate"}
                </button>
                <button
                  type="button"
                  class="admin-row-btn warn"
                  data-action="force-logout"
                  data-user-id="${uid}"
                  ${sessions === 0 ? 'disabled title="No active sessions"' : ""}
                >
                  Force logout
                </button>
              </div>
            </td>
          </tr>`;
      })
      .join("");
  }

  async function loadUsers() {
    const search = (document.getElementById("adminUserSearch")?.value || "").trim();
    const role = document.getElementById("adminRoleFilter")?.value || "";
    const status = document.getElementById("adminStatusFilter")?.value || "";
    const params = new URLSearchParams({ limit: "100", skip: "0" });
    if (search) params.set("search", search);
    if (role) params.set("role", role);
    if (status) params.set("is_active", status);

    const data = await apiRequest(`/api/v1/admin/users?${params.toString()}`);
    if (!data) return;
    renderUsers(data.users || [], data.total || 0);
  }

  async function refreshAll() {
    await loadStats();
    await loadUsers();
  }

  function bindEvents() {
    const refreshBtn = document.getElementById("adminRefreshBtn");
    refreshBtn?.addEventListener("click", async () => {
      refreshBtn.disabled = true;
      refreshBtn.classList.add("is-loading");
      try {
        await refreshAll();
        showToast("Admin data refreshed.", "success");
      } catch (err) {
        showToast(err.message || "Failed to refresh admin data.", "error");
      } finally {
        refreshBtn.disabled = false;
        refreshBtn.classList.remove("is-loading");
      }
    });

    const clearCacheBtn = document.getElementById("adminClearCacheBtn");
    clearCacheBtn?.addEventListener("click", async () => {
      let cacheNote = "This will delete all cached AI/RAG answers for every user.";
      if (!lastCacheStatus.redis_enabled) {
        cacheNote = "Redis cache is currently disabled. Do you still want to run the clear check?";
      } else if (!lastCacheStatus.connected) {
        cacheNote = "Redis cache appears unavailable right now. Do you still want to attempt clearing it?";
      }
      const confirmed = await confirmDialog({
        title: "Clear RAG cache?",
        message: `${cacheNote} Next questions will be freshly recomputed.`,
        yesLabel: "Yes, clear",
        noLabel: "No",
      });
      if (!confirmed) return;

      clearCacheBtn.disabled = true;
      try {
        const res = await apiRequest("/api/v1/admin/cache/clear", { method: "POST" });
        if (res) {
          showToast(res.message || "Cache cleared.", "success");
          await loadStats();
        }
      } catch (err) {
        showToast(err.message || "Unable to clear cache.", "error");
      } finally {
        clearCacheBtn.disabled = false;
      }
    });

    document.getElementById("adminUserSearch")?.addEventListener("input", () => {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(() => {
        loadUsers().catch((err) => showToast(err.message || "Failed to load users.", "error"));
      }, 250);
    });
    document.getElementById("adminRoleFilter")?.addEventListener("change", () => {
      loadUsers().catch((err) => showToast(err.message || "Failed to load users.", "error"));
    });
    document.getElementById("adminStatusFilter")?.addEventListener("change", () => {
      loadUsers().catch((err) => showToast(err.message || "Failed to load users.", "error"));
    });

    const tbody = document.getElementById("adminUsersBody");
    tbody?.addEventListener("click", async (event) => {
      const roleBtn = event.target.closest('button[data-action="change-role"]');
      if (roleBtn && !roleBtn.disabled) {
        const userId = roleBtn.dataset.userId;
        const nextRole = roleBtn.dataset.nextRole;
        roleBtn.disabled = true;
        try {
          const res = await apiRequest(`/api/v1/admin/users/${encodeURIComponent(userId)}/role`, {
            method: "PATCH",
            body: JSON.stringify({ role: nextRole }),
          });
          if (res) {
            showToast(res.message || "Role updated.", "success");
            await refreshAll();
          }
        } catch (err) {
          showToast(err.message || "Failed to update role.", "error");
        } finally {
          roleBtn.disabled = false;
        }
        return;
      }

      const statusBtn = event.target.closest('button[data-action="toggle-status"]');
      if (statusBtn && !statusBtn.disabled) {
        const userId = statusBtn.dataset.userId;
        const nextActive = statusBtn.dataset.nextActive === "true";
        statusBtn.disabled = true;
        try {
          const res = await apiRequest(`/api/v1/admin/users/${encodeURIComponent(userId)}/status`, {
            method: "PATCH",
            body: JSON.stringify({ is_active: nextActive }),
          });
          if (res) {
            showToast(res.message || "User status updated.", "success");
            await refreshAll();
          }
        } catch (err) {
          showToast(err.message || "Failed to update status.", "error");
        } finally {
          statusBtn.disabled = false;
        }
        return;
      }

      const logoutBtn = event.target.closest('button[data-action="force-logout"]');
      if (logoutBtn && !logoutBtn.disabled) {
        const userId = logoutBtn.dataset.userId;
        logoutBtn.disabled = true;
        try {
          const res = await apiRequest(`/api/v1/admin/users/${encodeURIComponent(userId)}/logout`, {
            method: "POST",
          });
          if (res) {
            showToast(res.message || "User sessions revoked.", "success");
            await refreshAll();
          }
        } catch (err) {
          showToast(err.message || "Failed to revoke sessions.", "error");
        } finally {
          logoutBtn.disabled = false;
        }
      }
    });
  }

  document.addEventListener("DOMContentLoaded", async () => {
    bindEvents();
    try {
      const meRes = await apiRequest("/api/auth/me");
      const user = meRes?.user;
      if (!user) return;
      if (user.role !== "admin") {
        window.location.replace("/dashboard");
        return;
      }
      if (user.email) {
        const listData = await apiRequest(
          `/api/v1/admin/users?search=${encodeURIComponent(user.email)}&limit=5`
        );
        const match = (listData?.users || []).find(
          (u) => String(u.email).toLowerCase() === String(user.email).toLowerCase()
        );
        if (match) {
          currentAdminId = String(match.id);
        }
      }
      await refreshAll();
    } catch (err) {
      showToast(err.message || "Failed to load admin console.", "error");
    }
    if (window.lucide) window.lucide.createIcons();
  });
})();
