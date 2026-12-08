/**
 * FinSight AI - Authentication Frontend Controller (Login & Register)
 * Integrates FinSightValidators and FinSightApi
 */
"use strict";

const SVG_ICONS = {
  eye: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"></path><circle cx="12" cy="12" r="3"></circle></svg>`,
  eyeOff: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"></path><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"></path><path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"></path><line x1="2" y1="2" x2="22" y2="22"></line></svg>`,
  circle: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle></svg>`,
  checkCircle: `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><path d="m9 12 2 2 4-4"></path></svg>`,
  alertCircle: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>`,
  checkSuccess: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>`,
  alertTriangle: `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>`
};

document.addEventListener("DOMContentLoaded", () => {
  initPasswordToggles();
  initCapsLockDetection();
  initPreFilledData();

  const loginForm = document.getElementById("loginForm");
  const registerForm = document.getElementById("registerForm");
  const forgotPasswordForm = document.getElementById("forgotPasswordForm");

  if (loginForm) {
    initLoginForm(loginForm);
  }

  if (registerForm) {
    initRegisterForm(registerForm);
  }

  if (forgotPasswordForm) {
    initForgotPasswordForm(forgotPasswordForm);
  }
});

/**
 * Password Visibility Toggles
 */
function initPasswordToggles() {
  setupToggle("password", "togglePasswordBtn");
  setupToggle("confirmPassword", "toggleConfirmPasswordBtn");
}

function setupToggle(inputId, buttonId) {
  const input = document.getElementById(inputId);
  const btn = document.getElementById(buttonId);
  if (!input || !btn) return;

  btn.addEventListener("click", () => {
    const isPassword = input.type === "password";
    input.type = isPassword ? "text" : "password";
    btn.setAttribute("aria-label", isPassword ? "Hide password" : "Show password");
    btn.innerHTML = isPassword ? SVG_ICONS.eyeOff : SVG_ICONS.eye;
    input.focus();
  });
}

/**
 * Caps Lock Warning Detection
 */
function initCapsLockDetection() {
  setupCapsWarning("password", "capsWarning");
  setupCapsWarning("confirmPassword", "confirmCapsWarning");
}

function setupCapsWarning(inputId, warningId) {
  const input = document.getElementById(inputId);
  const warning = document.getElementById(warningId);
  if (!input || !warning) return;

  const updateCapsState = (e) => {
    if (e.getModifierState && typeof e.getModifierState === "function") {
      const isCaps = e.getModifierState("CapsLock");
      warning.classList.toggle("show", isCaps);
    }
  };

  input.addEventListener("keydown", updateCapsState);
  input.addEventListener("keyup", updateCapsState);
  input.addEventListener("blur", () => {
    warning.classList.remove("show");
  });
}

let authAlertTimer = null;

/**
 * Read one-time sessionStorage values for login pre-fill & banners
 */
function initPreFilledData() {
  const loginForm = document.getElementById("loginForm");
  const registerForm = document.getElementById("registerForm");
  const forgotPasswordForm = document.getElementById("forgotPasswordForm");

  // NEVER show logout banners or login pre-fill on register page or forgot password page
  if (registerForm || forgotPasswordForm) {
    sessionStorage.removeItem("auth_success_banner");
    sessionStorage.removeItem("auth_expired_banner");
    hideAlert();
    return;
  }

  // Only proceed if on the Login page
  if (!loginForm) return;

  const identifierInput = document.getElementById("identifier");
  const passwordInput = document.getElementById("password");

  const urlParams = new URLSearchParams(window.location.search);
  const loggedOutParam = urlParams.get("logged_out");
  const registeredParam = urlParams.get("registered");
  const resetParam = urlParams.get("reset");

  const justRegistered = sessionStorage.getItem("auth_just_registered");
  const prefill = sessionStorage.getItem("auth_prefill_identifier");
  const successBanner = sessionStorage.getItem("auth_success_banner");

  // Immediately clear one-time banners from sessionStorage so they never leak
  if (successBanner) {
    sessionStorage.removeItem("auth_success_banner");
  }
  if (justRegistered) {
    sessionStorage.removeItem("auth_just_registered");
  }
  if (prefill) {
    sessionStorage.removeItem("auth_prefill_identifier");
  }

  // Read one-time alerts:
  // "You have been logged out successfully." -> appears on login card for 3.5 seconds, then auto-hides
  if (loggedOutParam === "1" || successBanner === "You have been logged out successfully.") {
    showAlert("You have been logged out successfully.", "success", 3500);
    if (window.history && window.history.replaceState) {
      const cleanUrl = window.location.pathname + (window.location.hash || "");
      window.history.replaceState({}, document.title, cleanUrl);
    }
  } else if (resetParam === "1" || (successBanner && successBanner.includes("Password reset"))) {
    showAlert("Password reset successfully! Please sign in with your new password.", "success", 4000);
    if (window.history && window.history.replaceState) {
      const cleanUrl = window.location.pathname + (window.location.hash || "");
      window.history.replaceState({}, document.title, cleanUrl);
    }
  } else if (registeredParam === "1" || justRegistered === "1") {
    showAlert("Account created successfully! Please sign in.", "success", 4000);
  } else if (successBanner) {
    showAlert(successBanner, "success", 4000);
  }

  // Read one-time session expiration notice
  const expiredBanner = sessionStorage.getItem("auth_expired_banner");
  if (expiredBanner) {
    sessionStorage.removeItem("auth_expired_banner");
    showAlert(expiredBanner, "warning", 4500);
  }

  // Autofill for newly registered or reset users redirecting immediately
  if ((justRegistered === "1" || resetParam === "1") && prefill && identifierInput) {
    identifierInput.value = prefill;
    if (passwordInput) {
      passwordInput.value = "";
      setTimeout(() => passwordInput.focus(), 80);
    }
    // Clean query param from browser address bar so refreshing or reopening tab won't repeat
    if (window.history && window.history.replaceState) {
      const cleanUrl = window.location.pathname + (window.location.hash || "");
      window.history.replaceState({}, document.title, cleanUrl);
    }
  } else {
    // Normal visit, reopening, old users, or refresh: strictly blank fields
    if (identifierInput) {
      identifierInput.value = "";
    }
    if (passwordInput) {
      passwordInput.value = "";
    }
    // Prevent aggressive browser autofill manager from injecting saved credentials on page open
    setTimeout(() => {
      if (identifierInput && document.activeElement !== identifierInput) {
        identifierInput.value = "";
      }
      if (passwordInput && document.activeElement !== passwordInput) {
        passwordInput.value = "";
      }
    }, 60);
  }
}

/**
 * Global Alert Banner Display with optional auto-dismiss duration
 */
function showAlert(messageHtml, type = "error", autoDismissMs = 0) {
  const banner = document.getElementById("alertBanner");
  const messageSpan = document.getElementById("alertMessage");
  if (!banner || !messageSpan) return;

  if (authAlertTimer) {
    clearTimeout(authAlertTimer);
    authAlertTimer = null;
  }

  banner.className = `alert-banner show alert-${type}`;
  messageSpan.innerHTML = messageHtml;

  const iconSvg = type === "success"
    ? SVG_ICONS.checkSuccess
    : type === "warning"
      ? SVG_ICONS.alertTriangle
      : SVG_ICONS.alertCircle;

  const existingIcon = banner.querySelector("svg");
  if (existingIcon) {
    existingIcon.outerHTML = iconSvg;
  }

  // Automatically fade/hide alert after specified duration (e.g. few seconds)
  if (autoDismissMs > 0) {
    authAlertTimer = setTimeout(() => {
      hideAlert();
    }, autoDismissMs);
  }
}

function hideAlert() {
  const banner = document.getElementById("alertBanner");
  if (banner) {
    banner.className = "alert-banner";
  }
  if (authAlertTimer) {
    clearTimeout(authAlertTimer);
    authAlertTimer = null;
  }
}

/**
 * Inline Field Error Handlers
 */
function setFieldError(fieldId, errorMsg) {
  let targetId = fieldId;
  let input = document.getElementById(targetId);
  if (!input && targetId === "confirm_password") {
    targetId = "confirmPassword";
    input = document.getElementById(targetId);
  }
  const wrapper = document.getElementById(`${targetId}Wrapper`);
  const errorDiv = document.getElementById(`${targetId}Error`);

  if (wrapper) wrapper.classList.add("has-error");
  if (errorDiv) {
    errorDiv.textContent = errorMsg;
    errorDiv.classList.add("show");
  }
  if (input) {
    input.setAttribute("aria-invalid", "true");
  }
}

function clearFieldError(fieldId) {
  let targetId = fieldId;
  let input = document.getElementById(targetId);
  if (!input && targetId === "confirm_password") {
    targetId = "confirmPassword";
    input = document.getElementById(targetId);
  }
  const wrapper = document.getElementById(`${targetId}Wrapper`);
  const errorDiv = document.getElementById(`${targetId}Error`);

  if (wrapper) wrapper.classList.remove("has-error");
  if (errorDiv) {
    errorDiv.textContent = "";
    errorDiv.classList.remove("show");
  }
  if (input) {
    input.removeAttribute("aria-invalid");
  }
}

function clearAllFieldErrors() {
  document.querySelectorAll(".input-wrapper").forEach((el) => el.classList.remove("has-error"));
  document.querySelectorAll(".field-error").forEach((el) => {
    el.textContent = "";
    el.classList.remove("show");
  });
  document.querySelectorAll(".form-input").forEach((el) => {
    el.removeAttribute("aria-invalid");
  });
}

/**
 * Submit Button Pending State
 */
function setButtonPending(btn, isPending) {
  if (!btn) return;
  btn.disabled = isPending;
  btn.classList.toggle("is-loading", isPending);
}

/**
 * Login Form Controller
 */
function initLoginForm(form) {
  const identifierInput = document.getElementById("identifier");
  const passwordInput = document.getElementById("password");
  const submitBtn = document.getElementById("submitBtn");

  identifierInput.addEventListener("input", () => clearFieldError("identifier"));
  passwordInput.addEventListener("input", () => clearFieldError("password"));

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAllFieldErrors();
    hideAlert();

    const identifier = (identifierInput.value || "").trim();
    const password = passwordInput.value || "";
    let firstInvalid = null;

    if (!identifier) {
      setFieldError("identifier", "Please enter your Email or Username.");
      firstInvalid = firstInvalid || identifierInput;
    }

    if (!password) {
      setFieldError("password", "Please enter your password.");
      firstInvalid = firstInvalid || passwordInput;
    }

    if (firstInvalid) {
      firstInvalid.focus();
      return;
    }

    setButtonPending(submitBtn, true);

    try {
      const rememberMe = document.getElementById("rememberMe")?.checked || false;

      const result = await window.FinSightApi.post("/api/auth/login", {
        identifier,
        password,
        remember_me: rememberMe
      });

      if (result && result.success !== false) {
        // Cache user credentials from MongoDB response for instant rendering
        if (result.user) {
          if (result.user.username) {
            localStorage.setItem("finsight_user_name", result.user.username);
          }
          if (result.user.email) {
            localStorage.setItem("finsight_user_email", result.user.email);
          }
          if (result.user.id) {
            localStorage.setItem("finsight_user_id", String(result.user.id));
          }
        }

        // Redirection to next ONLY if next is a key of PROTECTED_PAGES, otherwise /dashboard
        const PROTECTED_PAGES = [
          "/dashboard",
          "/transactions",
          "/budgets",
          "/goals",
          "/insights",
          "/analytics",
          "/reports",
          "/imports"
        ];
        const urlParams = new URLSearchParams(window.location.search);
        const rawNext = urlParams.get("next");
        let next = "/dashboard";
        if (rawNext && rawNext.startsWith("/") && !rawNext.startsWith("//") && !rawNext.includes("\\")) {
          const baseNext = rawNext.split("?")[0].split("#")[0].replace(/\/+$/, "") || "/";
          if (PROTECTED_PAGES.includes(baseNext)) {
            next = rawNext;
          }
        }
        window.location.href = next;
      }
    } catch (err) {
      const status = err.status;
      const code = err.code;
      const message = err.message || "Login failed.";

      if (status === 401 && code === "USER_NOT_FOUND") {
        const registerUrl = `/register?email=${encodeURIComponent(identifier)}`;
        showAlert(
          `<div>We couldn't find an account with this email/username. New here?</div>` +
          `<a href="${registerUrl}" class="alert-action-btn">Sign Up</a>`,
          "error"
        );
        identifierInput.focus();
      } else if (status === 429 || code === "ACCOUNT_LOCKED") {
        showAlert(message, "warning");
      } else if (err.field) {
        setFieldError(err.field, message);
        const el = document.getElementById(err.field);
        if (el) el.focus();
      } else {
        showAlert(message, "error");
        passwordInput.focus();
      }
    } finally {
      setButtonPending(submitBtn, false);
    }
  });
}

/**
 * Register Form Controller with Live Validation & Password Metrics
 */
function initRegisterForm(form) {
  const usernameInput = document.getElementById("username");
  const emailInput = document.getElementById("email");
  const passwordInput = document.getElementById("password");
  const confirmPasswordInput = document.getElementById("confirmPassword");
  const submitBtn = document.getElementById("submitBtn");
  const pwdStrengthContainer = document.getElementById("pwdStrengthContainer");

  // Pre-fill email from query parameter if present (e.g. from login USER_NOT_FOUND)
  const urlParams = new URLSearchParams(window.location.search);
  const emailParam = urlParams.get("email");
  if (emailParam && emailInput) {
    emailInput.value = emailParam;
  }

<<<<<<< HEAD
  // Live Username Validation
  usernameInput.addEventListener("input", () => {
    clearFieldError("username");
    const u = usernameInput.value;
    if (u) {
      const res = window.FinSightValidators.validateUsername(u);
      if (!res.valid) {
        setFieldError("username", res.error);
      }
    }
  });

  // Live Email Validation
  emailInput.addEventListener("input", () => {
    clearFieldError("email");
    const e = emailInput.value;
    if (e && e.includes("@")) {
      const res = window.FinSightValidators.validateEmail(e);
      if (!res.valid) {
        setFieldError("email", res.error);
      }
    }
  });

=======
  let usernameDebounceTimer = null;
  let emailDebounceTimer = null;
  let usernameReqSeq = 0;
  let emailReqSeq = 0;
  const takenState = {
    usernameValue: null,
    usernameMessage: "",
    emailValue: null,
    emailMessage: "",
  };

  async function checkUsernameAvailability() {
    const trimmed = (usernameInput.value || "").trim();
    const norm = trimmed.toLowerCase();
    const syntax = window.FinSightValidators.validateUsername(trimmed);
    if (!trimmed || !syntax.valid) {
      return;
    }
    const reqId = ++usernameReqSeq;
    try {
      const res = await window.FinSightApi.get(
        `/api/auth/register/check-availability?username=${encodeURIComponent(trimmed)}`
      );
      if (reqId !== usernameReqSeq) return;
      if ((usernameInput.value || "").trim().toLowerCase() !== norm) return;

      if (res && res.username_available === false) {
        const msg = res.username_message || "This username is already taken.";
        takenState.usernameValue = norm;
        takenState.usernameMessage = msg;
        setFieldError("username", msg);
      } else {
        if (takenState.usernameValue === norm) {
          takenState.usernameValue = null;
          takenState.usernameMessage = "";
        }
        clearFieldError("username");
      }
    } catch (_) {
      // Network hiccup during typing leaves server-side submit check as fallback
    }
  }

  async function checkEmailAvailability() {
    const trimmed = (emailInput.value || "").trim().toLowerCase();
    const syntax = window.FinSightValidators.validateEmail(trimmed);
    if (!trimmed || !syntax.valid) {
      return;
    }
    const reqId = ++emailReqSeq;
    try {
      const res = await window.FinSightApi.get(
        `/api/auth/register/check-availability?email=${encodeURIComponent(trimmed)}`
      );
      if (reqId !== emailReqSeq) return;
      if ((emailInput.value || "").trim().toLowerCase() !== trimmed) return;

      if (res && res.email_available === false) {
        const msg = res.email_message || "An account with this email already exists.";
        takenState.emailValue = trimmed;
        takenState.emailMessage = msg;
        setFieldError("email", msg);
      } else {
        if (takenState.emailValue === trimmed) {
          takenState.emailValue = null;
          takenState.emailMessage = "";
        }
        clearFieldError("email");
      }
    } catch (_) {
      // Network hiccup during typing leaves server-side submit check as fallback
    }
  }

  // Live Username Validation (syntax + debounced duplicate check)
  usernameInput.addEventListener("input", () => {
    clearTimeout(usernameDebounceTimer);
    usernameReqSeq++;
    const u = usernameInput.value;
    const norm = (u || "").trim().toLowerCase();
    if (!u) {
      takenState.usernameValue = null;
      takenState.usernameMessage = "";
      clearFieldError("username");
      return;
    }
    const res = window.FinSightValidators.validateUsername(u);
    if (!res.valid) {
      takenState.usernameValue = null;
      takenState.usernameMessage = "";
      setFieldError("username", res.error);
      return;
    }
    if (takenState.usernameValue === norm) {
      setFieldError("username", takenState.usernameMessage);
      return;
    }
    clearFieldError("username");
    usernameDebounceTimer = setTimeout(() => {
      void checkUsernameAvailability();
    }, 280);
  });

  usernameInput.addEventListener("blur", () => {
    clearTimeout(usernameDebounceTimer);
    const u = (usernameInput.value || "").trim();
    if (!u) return;
    const res = window.FinSightValidators.validateUsername(u);
    if (!res.valid) {
      setFieldError("username", res.error);
      return;
    }
    void checkUsernameAvailability();
  });

  // Live Email Validation (syntax + debounced duplicate check)
  emailInput.addEventListener("input", () => {
    clearTimeout(emailDebounceTimer);
    emailReqSeq++;
    const e = emailInput.value;
    const norm = (e || "").trim().toLowerCase();
    if (!e) {
      takenState.emailValue = null;
      takenState.emailMessage = "";
      clearFieldError("email");
      return;
    }
    if (e.includes("@")) {
      const res = window.FinSightValidators.validateEmail(e);
      if (!res.valid) {
        takenState.emailValue = null;
        takenState.emailMessage = "";
        setFieldError("email", res.error);
        return;
      }
      if (takenState.emailValue === norm) {
        setFieldError("email", takenState.emailMessage);
        return;
      }
      clearFieldError("email");
      emailDebounceTimer = setTimeout(() => {
        void checkEmailAvailability();
      }, 280);
    } else {
      clearFieldError("email");
    }
  });

  emailInput.addEventListener("blur", () => {
    clearTimeout(emailDebounceTimer);
    const e = (emailInput.value || "").trim().toLowerCase();
    if (!e) return;
    const res = window.FinSightValidators.validateEmail(e);
    if (!res.valid) {
      setFieldError("email", res.error);
      return;
    }
    void checkEmailAvailability();
  });

  if (emailParam && window.FinSightValidators.validateEmail(emailParam).valid) {
    void checkEmailAvailability();
  }

>>>>>>> dev
  // Live Password Validation & Strength Meter
  const updatePasswordMetrics = () => {
    const p = passwordInput.value;
    const u = usernameInput.value;
    const e = emailInput.value;

    if (!p) {
      pwdStrengthContainer.classList.remove("show");
      clearFieldError("password");
      return;
    }

    pwdStrengthContainer.classList.add("show");
    const metrics = window.FinSightValidators.validatePassword(p, u, e);

    // Update Checklist Ticks
    updateChecklistItem("ruleLength", metrics.rules.length);
    updateChecklistItem("ruleUpper", metrics.rules.upper);
    updateChecklistItem("ruleLower", metrics.rules.lower);
    updateChecklistItem("ruleNumber", metrics.rules.number);
    updateChecklistItem("ruleSpecial", metrics.rules.special);

    // Update Strength Bars
    updateStrengthBars(metrics.score, metrics.label);

    if (!metrics.valid && p.length >= 8) {
      setFieldError("password", metrics.error);
    } else {
      clearFieldError("password");
    }

    // Also update confirm password if filled
    if (confirmPasswordInput.value) {
      const cRes = window.FinSightValidators.validateConfirmPassword(confirmPasswordInput.value, p);
      if (!cRes.valid) {
        setFieldError("confirmPassword", cRes.error);
      } else {
        clearFieldError("confirmPassword");
      }
    }
  };

  passwordInput.addEventListener("input", updatePasswordMetrics);

  // Live Confirm Password Validation
  confirmPasswordInput.addEventListener("input", () => {
    clearFieldError("confirmPassword");
    const cp = confirmPasswordInput.value;
    const p = passwordInput.value;
    if (cp) {
      const res = window.FinSightValidators.validateConfirmPassword(cp, p);
      if (!res.valid) {
        setFieldError("confirmPassword", res.error);
      }
    }
  });

  // Form Submit Handler
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAllFieldErrors();
    hideAlert();

    const username = (usernameInput.value || "").trim();
    const email = (emailInput.value || "").trim().toLowerCase();
    const password = passwordInput.value || "";
    const confirmPassword = confirmPasswordInput.value || "";

    // Validate fields
    const uRes = window.FinSightValidators.validateUsername(username);
    const eRes = window.FinSightValidators.validateEmail(email);
    const pRes = window.FinSightValidators.validatePassword(password, username, email);
    const cpRes = window.FinSightValidators.validateConfirmPassword(confirmPassword, password);

    let firstInvalid = null;

    if (!uRes.valid) {
      setFieldError("username", uRes.error);
      firstInvalid = firstInvalid || usernameInput;
<<<<<<< HEAD
=======
    } else if (takenState.usernameValue === username.toLowerCase()) {
      setFieldError("username", takenState.usernameMessage || "This username is already taken.");
      firstInvalid = firstInvalid || usernameInput;
>>>>>>> dev
    }
    if (!eRes.valid) {
      setFieldError("email", eRes.error);
      firstInvalid = firstInvalid || emailInput;
<<<<<<< HEAD
=======
    } else if (takenState.emailValue === email) {
      setFieldError("email", takenState.emailMessage || "An account with this email already exists.");
      firstInvalid = firstInvalid || emailInput;
>>>>>>> dev
    }
    if (!pRes.valid) {
      setFieldError("password", pRes.error);
      firstInvalid = firstInvalid || passwordInput;
    }
    if (!cpRes.valid) {
      setFieldError("confirmPassword", cpRes.error);
      firstInvalid = firstInvalid || confirmPasswordInput;
    }

    if (firstInvalid) {
      firstInvalid.focus();
      return;
    }

    setButtonPending(submitBtn, true);

    try {
      const result = await window.FinSightApi.post("/api/auth/register", {
        username,
        email,
        password,
        confirm_password: confirmPassword
      });

      if (result && result.success !== false) {
        // Store one-time flag & identifier in sessionStorage (consumed once immediately on login redirect)
        sessionStorage.setItem("auth_just_registered", "1");
        sessionStorage.setItem("auth_prefill_identifier", email || username);
        sessionStorage.setItem("auth_success_banner", "Account created successfully! Please sign in.");

        // Redirect to /?registered=1
        window.location.href = "/?registered=1";
      }
    } catch (err) {
      const field = err.field;
      const message = err.message || "Registration failed.";

      if (field) {
        setFieldError(field, message);
        const el = document.getElementById(field);
        if (el) el.focus();
      } else {
        showAlert(message, "error");
      }
    } finally {
      setButtonPending(submitBtn, false);
    }
  });
}

/**
 * Checklist Icon & State Updater
 */
function updateChecklistItem(elemId, isValid) {
  const item = document.getElementById(elemId);
  if (!item) return;

  item.classList.toggle("valid", isValid);
  const icon = item.querySelector("svg");
  if (icon) {
    icon.outerHTML = isValid ? SVG_ICONS.checkCircle : SVG_ICONS.circle;
  }
}

/**
 * Strength Meter Progress & Color Updater
 */
function updateStrengthBars(score, label) {
  const seg1 = document.getElementById("strengthSeg1");
  const seg2 = document.getElementById("strengthSeg2");
  const seg3 = document.getElementById("strengthSeg3");
  const seg4 = document.getElementById("strengthSeg4");
  const labelEl = document.getElementById("strengthLabel");

  if (!seg1 || !seg2 || !seg3 || !seg4 || !labelEl) return;

  const defaultBg = "#E2E8F0";
  let activeColor = defaultBg;
  if (score === 1) activeColor = "#EF4444"; // Red
  else if (score === 2) activeColor = "#F59E0B"; // Orange
  else if (score === 3) activeColor = "#10B981"; // Green
  else if (score === 4) activeColor = "#059669"; // Emerald

  seg1.style.backgroundColor = score >= 1 ? activeColor : defaultBg;
  seg2.style.backgroundColor = score >= 2 ? activeColor : defaultBg;
  seg3.style.backgroundColor = score >= 3 ? activeColor : defaultBg;
  seg4.style.backgroundColor = score >= 4 ? activeColor : defaultBg;

  labelEl.textContent = `Strength: ${label}`;
  labelEl.style.color = score === 0 ? "var(--text-muted)" : activeColor;
}

/**
 * Forgot / Reset Password Form Controller
 */
function initForgotPasswordForm(form) {
  const identifierInput = document.getElementById("identifier");
  const passwordInput = document.getElementById("password");
  const confirmPasswordInput = document.getElementById("confirmPassword");
  const submitBtn = document.getElementById("submitBtn");

  if (!identifierInput || !passwordInput || !confirmPasswordInput) return;

  identifierInput.addEventListener("input", () => clearFieldError("identifier"));

  // Live Password Metrics & Checklist Updater
  const updatePasswordMetrics = () => {
    const p = passwordInput.value || "";
    const idVal = identifierInput.value || "";

    const lenValid = p.length >= 8 && p.length <= 64;
    const upValid = /[A-Z]/.test(p);
    const lowValid = /[a-z]/.test(p);
    const numValid = /[0-9]/.test(p);
    const specValid = /[!@#$%^&*(),.?":{}|<>\-_+=\[\]\\;'/`~]/.test(p);

    updateChecklistItem("ruleLength", lenValid);
    updateChecklistItem("ruleUpper", upValid);
    updateChecklistItem("ruleLower", lowValid);
    updateChecklistItem("ruleNumber", numValid);
    updateChecklistItem("ruleSpecial", specValid);

    const metrics = window.FinSightValidators.validatePassword(p, idVal, idVal);
    updateStrengthBars(metrics.score, metrics.label);

    if (!metrics.valid && p.length >= 8) {
      setFieldError("password", metrics.error);
    } else {
      clearFieldError("password");
    }

    if (confirmPasswordInput.value) {
      const cRes = window.FinSightValidators.validateConfirmPassword(confirmPasswordInput.value, p);
      if (!cRes.valid) {
        setFieldError("confirmPassword", cRes.error);
      } else {
        clearFieldError("confirmPassword");
      }
    }
  };

  passwordInput.addEventListener("input", updatePasswordMetrics);

  confirmPasswordInput.addEventListener("input", () => {
    clearFieldError("confirmPassword");
    const cp = confirmPasswordInput.value;
    const p = passwordInput.value;
    if (cp) {
      const res = window.FinSightValidators.validateConfirmPassword(cp, p);
      if (!res.valid) {
        setFieldError("confirmPassword", res.error);
      }
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearAllFieldErrors();
    hideAlert();

    const identifier = (identifierInput.value || "").trim();
    const password = passwordInput.value || "";
    const confirmPassword = confirmPasswordInput.value || "";

    let firstInvalid = null;

    if (!identifier) {
      setFieldError("identifier", "Please enter your Email or Username.");
      firstInvalid = firstInvalid || identifierInput;
    }

    const pRes = window.FinSightValidators.validatePassword(password, identifier, identifier);
    const cpRes = window.FinSightValidators.validateConfirmPassword(confirmPassword, password);

    if (!pRes.valid) {
      setFieldError("password", pRes.error);
      firstInvalid = firstInvalid || passwordInput;
    }
    if (!cpRes.valid) {
      setFieldError("confirmPassword", cpRes.error);
      firstInvalid = firstInvalid || confirmPasswordInput;
    }

    if (firstInvalid) {
      firstInvalid.focus();
      return;
    }

    setButtonPending(submitBtn, true);

    try {
      const result = await window.FinSightApi.post("/api/auth/reset-password", {
        identifier,
        new_password: password,
        confirm_password: confirmPassword
      });

      if (result && result.success !== false) {
        sessionStorage.setItem("auth_prefill_identifier", identifier);
        sessionStorage.setItem("auth_success_banner", "Password reset successfully! Please sign in with your new password.");
        window.location.href = "/?reset=1";
      }
    } catch (err) {
      const field = err.field;
      const message = err.message || "Failed to reset password.";

      if (field) {
        setFieldError(field, message);
        const el = document.getElementById(field);
        if (el) el.focus();
      } else {
        showAlert(message, "error");
      }
    } finally {
      setButtonPending(submitBtn, false);
    }
  });
}

