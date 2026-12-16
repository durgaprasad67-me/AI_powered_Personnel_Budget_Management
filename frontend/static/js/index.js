/* Landing page interactions: mobile menu, FAQ accordion, policy dialogs, and footer year */
(function () {
  "use strict";

  /* 1. Auto-updating copyright year */
  const yearEl = document.getElementById("currentYear");
  if (yearEl) {
    yearEl.textContent = String(new Date().getFullYear());
  }

  /* 2. Mobile menu dropdown toggle with smooth height transition */
  const menuToggleBtn = document.getElementById("menuToggleBtn");
  const mobileMenu = document.getElementById("mobileMenu");

  function setMobileMenuOpen(isOpen) {
    if (!menuToggleBtn || !mobileMenu) return;
    menuToggleBtn.setAttribute("aria-expanded", String(isOpen));
    if (isOpen) {
      mobileMenu.hidden = false;
      requestAnimationFrame(() => {
        mobileMenu.classList.add("is-open");
      });
    } else {
      mobileMenu.classList.remove("is-open");
      const onTransitionEnd = (event) => {
        if (event.propertyName === "grid-template-rows" && !mobileMenu.classList.contains("is-open")) {
          mobileMenu.hidden = true;
        }
      };
      mobileMenu.addEventListener("transitionend", onTransitionEnd, { once: true });
      /* Fallback when reduced motion disables transitionend */
      setTimeout(() => {
        if (!mobileMenu.classList.contains("is-open")) {
          mobileMenu.hidden = true;
        }
      }, 320);
    }
  }

  if (menuToggleBtn && mobileMenu) {
    menuToggleBtn.addEventListener("click", () => {
      const expanded = menuToggleBtn.getAttribute("aria-expanded") === "true";
      setMobileMenuOpen(!expanded);
    });

    /* Close mobile dropdown when a link inside it is clicked */
    mobileMenu.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => setMobileMenuOpen(false));
    });

    /* Close mobile menu when pressing Escape */
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && menuToggleBtn.getAttribute("aria-expanded") === "true") {
        setMobileMenuOpen(false);
        menuToggleBtn.focus();
      }
    });
  }

  /* 3. Smooth FAQ accordion with aria-expanded management */
  const faqItems = document.querySelectorAll(".faq-item");
  faqItems.forEach((item) => {
    const trigger = item.querySelector(".faq-trigger");
    if (!trigger) return;

    trigger.addEventListener("click", () => {
      const isCurrentlyOpen = trigger.getAttribute("aria-expanded") === "true";

      /* Collapse other items for a clean single-open accordion */
      faqItems.forEach((otherItem) => {
        const otherTrigger = otherItem.querySelector(".faq-trigger");
        if (otherItem !== item && otherTrigger) {
          otherTrigger.setAttribute("aria-expanded", "false");
          otherItem.classList.remove("is-open");
        }
      });

      trigger.setAttribute("aria-expanded", String(!isCurrentlyOpen));
      item.classList.toggle("is-open", !isCurrentlyOpen);
    });
  });

  /* 4. Footer Privacy Policy & Terms modal dialogs */
  document.querySelectorAll("[data-dialog]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const dialogId = btn.getAttribute("data-dialog");
      const dialog = dialogId ? document.getElementById(dialogId) : null;
      if (dialog && typeof dialog.showModal === "function") {
        dialog.showModal();
      }
    });
  });

  document.querySelectorAll("dialog.policy-dialog").forEach((dialog) => {
    const closeBtn = dialog.querySelector("[data-close-dialog]");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => dialog.close());
    }
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) {
        dialog.close();
      }
    });
  });
})();
