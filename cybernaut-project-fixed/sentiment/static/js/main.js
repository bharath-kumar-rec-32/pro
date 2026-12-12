/* ==========================================================================
   main.js
   Shared logic used on every page:
     - Dark / light theme toggle (persists for the session via a JS var,
       since browser storage APIs are not used here)
     - Landing page: URL validation + submit-to-scrape workflow
   ========================================================================== */

(function () {
  "use strict";

  // In-memory theme flag (no localStorage/sessionStorage per project constraints).
  window.__sentiscopeTheme = window.__sentiscopeTheme || "light";

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-bs-theme", theme);
    window.__sentiscopeTheme = theme;

    const moonIcon = document.getElementById("iconMoon");
    const sunIcon = document.getElementById("iconSun");
    if (moonIcon && sunIcon) {
      if (theme === "dark") {
        moonIcon.classList.add("d-none");
        sunIcon.classList.remove("d-none");
      } else {
        sunIcon.classList.add("d-none");
        moonIcon.classList.remove("d-none");
      }
    }
  }

  function initThemeToggle() {
    applyTheme(window.__sentiscopeTheme);
    const btn = document.getElementById("themeToggle");
    if (!btn) return;
    btn.addEventListener("click", function () {
      const next = window.__sentiscopeTheme === "dark" ? "light" : "dark";
      applyTheme(next);
    });
  }

  function isLikelyFlipkartUrl(value) {
    if (!value) return false;
    try {
      const parsed = new URL(value.trim());
      if (!["http:", "https:"].includes(parsed.protocol)) return false;
      return parsed.hostname.toLowerCase().includes("flipkart.");
    } catch (err) {
      return false;
    }
  }

  function showFormError(message) {
    const el = document.getElementById("formError");
    if (!el) return;
    el.textContent = message;
    el.classList.remove("d-none");
  }

  function hideFormError() {
    const el = document.getElementById("formError");
    if (!el) return;
    el.classList.add("d-none");
    el.textContent = "";
  }

  function setButtonLoading(isLoading) {
    const btn = document.getElementById("analyzeBtn");
    const spinner = document.getElementById("btnSpinner");
    const label = btn ? btn.querySelector(".btn-label") : null;
    if (!btn) return;
    btn.disabled = isLoading;
    if (spinner) spinner.classList.toggle("d-none", !isLoading);
    if (label) label.textContent = isLoading ? "Analyzing…" : "Analyze Reviews";
  }

  function showOverlay(show) {
    const overlay = document.getElementById("loadingOverlay");
    if (!overlay) return;
    overlay.classList.toggle("d-none", !show);
  }

  function initScrapeForm() {
    const form = document.getElementById("scrapeForm");
    if (!form) return;

    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      hideFormError();

      const input = document.getElementById("productUrl");
      const url = (input.value || "").trim();

      if (!isLikelyFlipkartUrl(url)) {
        showFormError("Please enter a valid Flipkart product URL (e.g. https://www.flipkart.com/product-name/p/itmXXXXXXXXXXXXX?pid=XXXXXXXXXXXXXXXX).");
        return;
      }

      setButtonLoading(true);
      showOverlay(true);

      try {
        const response = await fetch((window.BASE || "") + "/api/scrape", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: url }),
        });

        const data = await response.json();

        if (response.status === 429) {
          throw new Error(data.error || "Too many requests. Please wait a moment and try again.");
        }
        if (!response.ok || !data.success) {
          throw new Error(data.error || "Something went wrong while scraping this product.");
        }

        window.location.href = (window.BASE || "") + "/dashboard/" + encodeURIComponent(data.product_id);
      } catch (err) {
        showOverlay(false);
        setButtonLoading(false);
        showFormError(err.message || "Network error. Please check your connection and try again.");
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initThemeToggle();
    initScrapeForm();
  });
})();
