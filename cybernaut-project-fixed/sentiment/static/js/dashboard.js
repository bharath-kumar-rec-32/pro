/* ==========================================================================
   dashboard.js
   Powers the product dashboard page:
     - Fetches product + review + sentiment-count data from the REST API
     - Renders a pie chart and a bar chart with Chart.js
     - Renders a searchable, sortable, paginated review table
     - Wires up CSV / PDF export links
   ========================================================================== */

(function () {
  "use strict";

  const ROWS_PER_PAGE = 10;

  const state = {
    productId: null,
    product: null,
    allReviews: [],
    filteredReviews: [],
    sortKey: null,
    sortDir: "asc",
    currentPage: 1,
    searchTerm: "",
    sentimentFilter: "all",
    pieChart: null,
    barChart: null,
  };

  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function getChartColors() {
    const styles = getComputedStyle(document.documentElement);
    return {
      positive: styles.getPropertyValue("--positive").trim() || "#1FA97D",
      negative: styles.getPropertyValue("--negative").trim() || "#E5484D",
      neutral: styles.getPropertyValue("--neutral").trim() || "#F5A524",
      text: styles.getPropertyValue("--text-secondary").trim() || "#5B6070",
      grid: styles.getPropertyValue("--border-color").trim() || "#E6E8F0",
    };
  }

  async function fetchProductData(productId) {
    const response = await fetch((window.BASE || "") + "/api/product/" + encodeURIComponent(productId));
    const data = await response.json();
    if (!response.ok || !data.success) {
      throw new Error(data.error || "Could not load this product.");
    }
    return data;
  }

  function renderProductOverview(product, totalReviews) {
    document.getElementById("productName").textContent = product.name || "Unknown Product";
    document.getElementById("productPrice").textContent = product.price || "N/A";
    document.getElementById("productRating").textContent = product.rating || "N/A";
    document.getElementById("reviewCount").textContent = totalReviews;

    const img = document.getElementById("productImage");
    img.src = product.image || "https://via.placeholder.com/160x160?text=No+Image";
    img.onerror = function () {
      img.src = "https://via.placeholder.com/160x160?text=No+Image";
    };

    const link = document.getElementById("productLink");
    link.href = product.url || "#";

    document.getElementById("exportCsv").href = (window.BASE || "") + "/api/export/csv/" + encodeURIComponent(product.product_id);
    document.getElementById("exportPdf").href = (window.BASE || "") + "/api/export/pdf/" + encodeURIComponent(product.product_id);
  }

  function renderCountCards(counts) {
    document.getElementById("countPositive").textContent = counts.Positive || 0;
    document.getElementById("countNegative").textContent = counts.Negative || 0;
    document.getElementById("countNeutral").textContent = counts.Neutral || 0;
  }

  function renderCharts(counts) {
    const colors = getChartColors();
    const labels = ["Positive", "Negative", "Neutral"];
    const values = [counts.Positive || 0, counts.Negative || 0, counts.Neutral || 0];
    const palette = [colors.positive, colors.negative, colors.neutral];

    const pieCtx = document.getElementById("pieChart").getContext("2d");
    if (state.pieChart) state.pieChart.destroy();
    state.pieChart = new Chart(pieCtx, {
      type: "pie",
      data: {
        labels: labels,
        datasets: [{ data: values, backgroundColor: palette, borderWidth: 0 }],
      },
      options: {
        responsive: true,
        plugins: {
          legend: { position: "bottom", labels: { color: colors.text } },
        },
      },
    });

    const barCtx = document.getElementById("barChart").getContext("2d");
    if (state.barChart) state.barChart.destroy();
    state.barChart = new Chart(barCtx, {
      type: "bar",
      data: {
        labels: labels,
        datasets: [
          {
            label: "Review Count",
            data: values,
            backgroundColor: palette,
            borderRadius: 8,
            maxBarThickness: 70,
          },
        ],
      },
      options: {
        responsive: true,
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { color: colors.text }, grid: { display: false } },
          y: {
            ticks: { color: colors.text, precision: 0 },
            grid: { color: colors.grid },
            beginAtZero: true,
          },
        },
      },
    });
  }

  function applyFiltersAndSort() {
    let rows = state.allReviews.slice();

    if (state.sentimentFilter !== "all") {
      rows = rows.filter((r) => r.sentiment_label === state.sentimentFilter);
    }

    if (state.searchTerm) {
      const term = state.searchTerm.toLowerCase();
      rows = rows.filter((r) => {
        return (
          (r.reviewer_name || "").toLowerCase().includes(term) ||
          (r.review_title || "").toLowerCase().includes(term) ||
          (r.review_text || "").toLowerCase().includes(term)
        );
      });
    }

    if (state.sortKey) {
      const key = state.sortKey;
      const dir = state.sortDir === "asc" ? 1 : -1;
      rows.sort((a, b) => {
        let valA = a[key] === undefined || a[key] === null ? "" : a[key];
        let valB = b[key] === undefined || b[key] === null ? "" : b[key];

        const numA = parseFloat(valA);
        const numB = parseFloat(valB);
        if (!isNaN(numA) && !isNaN(numB) && key === "review_rating") {
          return (numA - numB) * dir;
        }
        return String(valA).localeCompare(String(valB)) * dir;
      });
    }

    state.filteredReviews = rows;
    state.currentPage = 1;
    renderTable();
  }

  function renderTable() {
    const tbody = document.getElementById("reviewTableBody");
    const total = state.filteredReviews.length;
    const totalPages = Math.max(1, Math.ceil(total / ROWS_PER_PAGE));
    if (state.currentPage > totalPages) state.currentPage = totalPages;

    const start = (state.currentPage - 1) * ROWS_PER_PAGE;
    const pageRows = state.filteredReviews.slice(start, start + ROWS_PER_PAGE);

    if (pageRows.length === 0) {
      tbody.innerHTML =
        '<tr><td colspan="6" class="text-center text-muted py-4">No reviews match your filters.</td></tr>';
    } else {
      tbody.innerHTML = pageRows
        .map((r) => {
          const badgeClass = "badge-sentiment badge-" + (r.sentiment_label || "Neutral");
          return (
            "<tr>" +
            "<td>" + escapeHtml(r.reviewer_name) + "</td>" +
            "<td>" + escapeHtml(r.review_title) + "</td>" +
            '<td class="review-text-cell"><p>' + escapeHtml(truncate(r.review_text, 140)) + "</p></td>" +
            "<td>" + escapeHtml(r.review_rating) + "</td>" +
            '<td><span class="' + badgeClass + '">' + escapeHtml(r.sentiment_label) + "</span></td>" +
            "<td>" + escapeHtml(r.review_date) + "</td>" +
            "</tr>"
          );
        })
        .join("");
    }

    document.getElementById("paginationInfo").textContent =
      total === 0
        ? "0 reviews"
        : "Showing " + (start + 1) + "–" + Math.min(start + ROWS_PER_PAGE, total) + " of " + total + " reviews";

    renderPaginationControls(totalPages);
  }

  function truncate(text, maxLen) {
    if (!text) return "";
    return text.length > maxLen ? text.slice(0, maxLen).trim() + "…" : text;
  }

  function renderPaginationControls(totalPages) {
    const container = document.getElementById("paginationControls");
    let html = "";

    const addItem = (page, label, disabled, active) => {
      html +=
        '<li class="page-item' + (disabled ? " disabled" : "") + (active ? " active" : "") + '">' +
        '<a href="#" class="page-link" data-page="' + page + '">' + label + "</a></li>";
    };

    addItem(state.currentPage - 1, "‹", state.currentPage === 1, false);

    const maxButtons = 5;
    let startPage = Math.max(1, state.currentPage - Math.floor(maxButtons / 2));
    let endPage = Math.min(totalPages, startPage + maxButtons - 1);
    startPage = Math.max(1, endPage - maxButtons + 1);

    for (let p = startPage; p <= endPage; p++) {
      addItem(p, String(p), false, p === state.currentPage);
    }

    addItem(state.currentPage + 1, "›", state.currentPage === totalPages, false);

    container.innerHTML = html;

    container.querySelectorAll(".page-link").forEach((link) => {
      link.addEventListener("click", function (event) {
        event.preventDefault();
        const page = parseInt(this.getAttribute("data-page"), 10);
        if (isNaN(page) || page < 1 || page > totalPages) return;
        state.currentPage = page;
        renderTable();
      });
    });
  }

  function wireTableControls() {
    document.getElementById("reviewSearch").addEventListener("input", function () {
      state.searchTerm = this.value.trim();
      applyFiltersAndSort();
    });

    document.getElementById("sentimentFilter").addEventListener("change", function () {
      state.sentimentFilter = this.value;
      applyFiltersAndSort();
    });

    document.querySelectorAll("th.sortable").forEach((th) => {
      th.addEventListener("click", function () {
        const key = this.getAttribute("data-sort");
        if (state.sortKey === key) {
          state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
        } else {
          state.sortKey = key;
          state.sortDir = "asc";
        }
        applyFiltersAndSort();
      });
    });
  }

  function showError(message) {
    document.getElementById("dashLoading").classList.add("d-none");
    const errorEl = document.getElementById("dashError");
    errorEl.textContent = message;
    errorEl.classList.remove("d-none");
  }

  async function init() {
    const root = document.getElementById("dashboardRoot");
    state.productId = root.getAttribute("data-product-id");

    try {
      const data = await fetchProductData(state.productId);
      state.product = data.product;
      state.allReviews = data.reviews || [];

      renderProductOverview(state.product, state.product.total_reviews_scraped || state.allReviews.length);
      renderCountCards(data.counts || {});
      renderCharts(data.counts || {});
      wireTableControls();
      applyFiltersAndSort();

      document.getElementById("dashLoading").classList.add("d-none");
      document.getElementById("dashContent").classList.remove("d-none");
    } catch (err) {
      showError(err.message || "Failed to load dashboard data.");
    }
  }

  // Re-render charts if the user toggles dark/light mode so colors stay in sync.
  document.addEventListener("DOMContentLoaded", function () {
    init();

    const themeBtn = document.getElementById("themeToggle");
    if (themeBtn) {
      themeBtn.addEventListener("click", function () {
        setTimeout(function () {
          if (state.product) {
            fetchProductData(state.productId)
              .then((data) => renderCharts(data.counts || {}))
              .catch(() => {});
          }
        }, 50);
      });
    }
  });
})();
