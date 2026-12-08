"use strict";

/* ==========================================================================
   FinSight AI - Analytics Page Controller
   Faithfully using the Overview Page (Dashboard) Color Palette & Design Tokens
   ========================================================================== */

const analytics$ = (id) => document.getElementById(id);

// All 8 supported transaction types mapped to the Overview Page color palette
const TYPE_CONFIG = {
  income: {
    label: "Income",
    stream: "inflow",
    color: "#10b981", // Bright Emerald Green
    bg: "#ecfdf5",
    icon: "arrow-down-left",
    description: "Salary, wages, business revenue, freelance",
  },
  investment_return: {
    label: "Investment Return",
    stream: "inflow",
    color: "#2563eb", // Bright Electric Blue
    bg: "#eff6ff",
    icon: "trending-up",
    description: "Dividends, capital gains, interest returns",
  },
  loan_taken: {
    label: "Loan Taken (Borrowed)",
    stream: "inflow",
    color: "#f59e0b", // Bright Warm Amber
    bg: "#fffbeb",
    icon: "landmark",
    description: "Loans received from banks, lenders, or peers",
  },
  loan_collected: {
    label: "Loan Collected (Repaid to You)",
    stream: "inflow",
    color: "#4f46e5", // Bright Deep Indigo
    bg: "#eef2ff",
    icon: "hand-coins",
    description: "Repayments received from money previously lent",
  },
  expense: {
    label: "Expense",
    stream: "outflow",
    color: "#f43f5e", // Bright Rose / Coral
    bg: "#fff1f2",
    icon: "arrow-up-right",
    description: "Living costs, bills, dining, leisure, groceries",
  },
  investment: {
    label: "Investment",
    stream: "outflow",
    color: "#7c3aed", // Bright Royal Violet
    bg: "#f5f3ff",
    icon: "piggy-bank",
    description: "SIPs, equity, mutual funds, gold, fixed deposits",
  },
  loan_repaid: {
    label: "Loan Repayment (EMI)",
    stream: "outflow",
    color: "#db2777", // Bright Hot Pink / Orchid
    bg: "#fdf2f8",
    icon: "receipt",
    description: "EMIs, loan installments, debt settlements",
  },
  loan_given: {
    label: "Loan Given (Lent)",
    stream: "outflow",
    color: "#0891b2", // Bright Cyan / Teal
    bg: "#ecfeff",
    icon: "badge-percent",
    description: "Money lent to friends, relatives, or partners",
  },
};

// Exact Category Doughnut Palette from Overview Page
const CATEGORY_PALETTE = [
  "#10b981", // bright emerald green
  "#f43f5e", // bright rose / coral
  "#2563eb", // bright electric royal blue
  "#7c3aed", // bright electric violet
  "#f59e0b", // bright warm amber
  "#06b6d4", // bright electric cyan
  "#db2777", // bright hot pink
  "#4f46e5", // bright deep indigo
  "#84cc16", // bright lime
  "#ea580c", // bright orange
  "#0d9488", // bright teal
  "#0284c7", // bright sky blue
];

// Active Chart.js instances
let outflowChartInstance = null;
let inflowChartInstance = null;
let cashflowChartInstance = null;
let allTypesChartInstance = null;

let currentAnalyticsData = null;
let currentFilter = "all";

function currentMonthValue() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

/* =========================================
   Render Executive Financial KPI Stat Cards
========================================= */
function renderStats(data) {
  const container = analytics$("analyticsStats");
  if (!container) return;

  const netCash = Number(data.net_cash_flow || 0);
  const netSurplusClass = netCash >= 0 ? "net-positive" : "net-negative";
  const netSurplusBadge = netCash >= 0 ? "inflow" : "outflow";
  const netSurplusLabel = netCash >= 0 ? "Net Cash Surplus" : "Net Cash Deficit";

<<<<<<< HEAD
=======
  const invested = Number(data.investments?.invested || 0);
  const returned = Number(data.investments?.returned || 0);
  const netInvestmentCashFlow = returned - invested;

  const loanInflow = Number(data.loans?.borrowed || 0) + Number(data.loans?.collected || 0);
  const loanOutflow = Number(data.loans?.repaid || 0) + Number(data.loans?.lent || 0);
  const netLoanCashFlow = loanInflow - loanOutflow;

>>>>>>> dev
  const cardsHtml = [
    `
    <article class="analytics-stat-card inflow">
      <div class="stat-header">
        <div class="stat-label-wrap">
          <span class="stat-label-eyebrow">Cash Inflows</span>
        </div>
        <div class="stat-icon-wrap inflow">
          <i data-lucide="arrow-down-left"></i>
        </div>
      </div>
      <div class="stat-value">${FinSight.money(data.total_cash_inflow)}</div>
      <div class="stat-footer">
        <span class="stat-badge-tag pill-amount-badge inflow">Total Inflow</span>
        <span class="stat-subtext" title="Income, returns, borrowings and collections">Income, Returns &amp; Borrowings</span>
      </div>
    </article>
    `,
    `
    <article class="analytics-stat-card outflow">
      <div class="stat-header">
        <div class="stat-label-wrap">
          <span class="stat-label-eyebrow">Cash Outflows</span>
        </div>
        <div class="stat-icon-wrap outflow">
          <i data-lucide="arrow-up-right"></i>
        </div>
      </div>
      <div class="stat-value">${FinSight.money(data.total_cash_outflow)}</div>
      <div class="stat-footer">
        <span class="stat-badge-tag pill-amount-badge outflow">Total Outflow</span>
        <span class="stat-subtext" title="Expenses, investments, repayments and loans given">Expenses, Investments &amp; EMIs</span>
      </div>
    </article>
    `,
    `
    <article class="analytics-stat-card ${netSurplusClass}">
      <div class="stat-header">
        <div class="stat-label-wrap">
          <span class="stat-label-eyebrow">Net Position</span>
        </div>
        <div class="stat-icon-wrap ${netSurplusClass}">
          <i data-lucide="scale"></i>
        </div>
      </div>
      <div class="stat-value">${FinSight.money(netCash)}</div>
      <div class="stat-footer">
        <span class="stat-badge-tag pill-amount-badge ${netSurplusBadge}">${netSurplusLabel}</span>
        <span class="stat-subtext">Total Inflow minus Outflow</span>
      </div>
    </article>
    `,
    `
    <article class="analytics-stat-card balance">
      <div class="stat-header">
        <div class="stat-label-wrap">
          <span class="stat-label-eyebrow">Operating Balance</span>
        </div>
        <div class="stat-icon-wrap balance">
          <i data-lucide="wallet"></i>
        </div>
      </div>
      <div class="stat-value">${FinSight.money(data.balance)}</div>
      <div class="stat-footer">
        <span class="stat-badge-tag" style="background:#eff6ff;color:#1d4ed8;border:1px solid #bfdbfe;">Income vs Expense</span>
        <span class="stat-subtext">Inc: ${FinSight.money(data.total_income)} | Exp: ${FinSight.money(data.total_expenses)}</span>
      </div>
    </article>
    `,
    `
    <article class="analytics-stat-card invest">
      <div class="stat-header">
        <div class="stat-label-wrap">
          <span class="stat-label-eyebrow">Investments</span>
        </div>
        <div class="stat-icon-wrap invest">
          <i data-lucide="trending-up"></i>
        </div>
      </div>
<<<<<<< HEAD
      <div class="stat-value">${FinSight.money(data.investments?.net_invested || 0)}</div>
      <div class="stat-footer">
        <span class="stat-badge-tag" style="background:#f5f3ff;color:#6d28d9;border:1px solid #ddd6fe;">Net Invested</span>
        <span class="stat-subtext">Put: ${FinSight.money(data.investments?.invested || 0)} | Got: ${FinSight.money(data.investments?.returned || 0)}</span>
=======
      <div class="stat-value">${FinSight.money(netInvestmentCashFlow)}</div>
      <div class="stat-footer">
        <span class="stat-badge-tag" style="background:#f5f3ff;color:#6d28d9;border:1px solid #ddd6fe;">Net Investment Cash Flow</span>
        <span class="stat-subtext" title="Got (returned inflow): ${FinSight.money(returned)} minus Put (invested outflow): ${FinSight.money(invested)}">Got: ${FinSight.money(returned)} | Put: ${FinSight.money(invested)}</span>
>>>>>>> dev
      </div>
    </article>
    `,
    `
    <article class="analytics-stat-card loan">
      <div class="stat-header">
        <div class="stat-label-wrap">
          <span class="stat-label-eyebrow">Debt Activity</span>
        </div>
        <div class="stat-icon-wrap loan">
          <i data-lucide="landmark"></i>
        </div>
      </div>
<<<<<<< HEAD
      <div class="stat-value">${FinSight.money((data.loans?.borrowed || 0) - (data.loans?.repaid || 0))}</div>
      <div class="stat-footer">
        <span class="stat-badge-tag" style="background:#fffbeb;color:#b45309;border:1px solid #fde68a;">Net Borrowing</span>
        <span class="stat-subtext">Borrowed: ${FinSight.money(data.loans?.borrowed || 0)} | Repaid: ${FinSight.money(data.loans?.repaid || 0)}</span>
=======
      <div class="stat-value">${FinSight.money(netLoanCashFlow)}</div>
      <div class="stat-footer">
        <span class="stat-badge-tag" style="background:#fffbeb;color:#b45309;border:1px solid #fde68a;">Net Loan Cash Flow</span>
        <span class="stat-subtext" title="Borrowed: ${FinSight.money(data.loans?.borrowed || 0)} + Collected: ${FinSight.money(data.loans?.collected || 0)} | Repaid: ${FinSight.money(data.loans?.repaid || 0)} + Lent: ${FinSight.money(data.loans?.lent || 0)}">In: ${FinSight.money(loanInflow)} | Out: ${FinSight.money(loanOutflow)}</span>
>>>>>>> dev
      </div>
    </article>
    `
  ].join("");

  container.innerHTML = cardsHtml;
}

/* =========================================
   Render Category Doughnut & Dynamic List
========================================= */
function renderCategorySection(canvasId, listId, badgeId, categoriesDict, totalAmount, emptyMessage, isOutflow) {
  const badge = analytics$(badgeId);
  const list = analytics$(listId);
  const canvas = analytics$(canvasId);

  if (badge) {
    badge.textContent = FinSight.money(totalAmount);
  }

  const entries = Object.entries(categoriesDict || {}).filter(([, val]) => Number(val) > 0);

  if (isOutflow && outflowChartInstance) {
    outflowChartInstance.destroy();
    outflowChartInstance = null;
  } else if (!isOutflow && inflowChartInstance) {
    inflowChartInstance.destroy();
    inflowChartInstance = null;
  }

  if (entries.length === 0 || Number(totalAmount) <= 0) {
    if (list) {
      list.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon-wrap"><i data-lucide="inbox"></i></div>
          <div>${emptyMessage}</div>
          <p>No activity recorded in this stream for ${analytics$("analyticsMonth").value}</p>
        </div>
      `;
    }
    return;
  }

  // Generate chart data using Overview Palette
  const labels = entries.map(([name]) => name);
  const data = entries.map(([, val]) => Number(val));
  const colors = entries.map((_, i) => CATEGORY_PALETTE[i % CATEGORY_PALETTE.length]);

  const newChart = new Chart(canvas, {
    type: "doughnut",
    data: {
      labels,
      datasets: [
        {
          data,
          backgroundColor: colors,
          borderColor: "#ffffff",
          borderWidth: 2,
          borderRadius: 4,
          spacing: 2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: false,
        },
        tooltip: {
          backgroundColor: "#0f172a",
          padding: 12,
          cornerRadius: 10,
          titleFont: { family: "Manrope", size: 13, weight: "700" },
          bodyFont: { family: "DM Sans", size: 12 },
          callbacks: {
            label: (context) => {
              const val = context.raw || 0;
              const pct = totalAmount > 0 ? ((val / totalAmount) * 100).toFixed(1) : 0;
              return ` ${context.label}: ${FinSight.money(val)} (${pct}%)`;
            },
          },
        },
      },
      cutout: "74%",
    },
  });

  if (isOutflow) {
    outflowChartInstance = newChart;
  } else {
    inflowChartInstance = newChart;
  }

  // Render dynamic list rows with horizontal progress bars
  if (list) {
    list.innerHTML = entries
      .map(([name, val], index) => {
        const amount = Number(val);
        const pct = totalAmount > 0 ? ((amount / totalAmount) * 100).toFixed(1) : "0.0";
        const color = colors[index];
        return `
          <div class="category-row">
            <div class="category-main">
              <div class="category-name-wrap">
                <span class="category-color-dot" style="background: ${color}"></span>
                <span class="category-name" title="${name}">${name}</span>
              </div>
              <div class="category-bar-track">
                <div class="category-bar-fill" style="width: ${pct}%; background: ${color}"></div>
              </div>
            </div>
            <div class="category-meta">
              <span class="category-amount">${FinSight.money(amount)}</span>
              <span class="category-pct">${pct}%</span>
            </div>
          </div>
        `;
      })
      .join("");
  }
}

/* =========================================
   Render Cash Flow Streams Comparison Chart
========================================= */
function renderCashflowComparison(data) {
  const canvas = analytics$("cashflowChart");
  if (!canvas) return;

  if (cashflowChartInstance) {
    cashflowChartInstance.destroy();
    cashflowChartInstance = null;
  }

  const inflow = Number(data.total_cash_inflow || 0);
  const outflow = Number(data.total_cash_outflow || 0);
  const net = Number(data.net_cash_flow || 0);

<<<<<<< HEAD
=======
  const cfg = getAnalyticsChartViewportConfig();

>>>>>>> dev
  cashflowChartInstance = new Chart(canvas, {
    type: "bar",
    data: {
      labels: ["Cash Inflow", "Cash Outflow", "Net Cash Flow"],
      datasets: [
        {
          label: "Volume",
          data: [inflow, outflow, net],
          backgroundColor: [
            "#10b981", // Bright Emerald Inflow
            "#f43f5e", // Bright Rose Outflow
            net >= 0 ? "#10b981" : "#f43f5e",
          ],
          borderRadius: 6,
          barPercentage: 0.55,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: false,
<<<<<<< HEAD
=======
          position: "bottom",
>>>>>>> dev
        },
        tooltip: {
          backgroundColor: "#0f172a",
          padding: 12,
          cornerRadius: 10,
          titleFont: { family: "Manrope", size: 13, weight: "700" },
          bodyFont: { family: "DM Sans", size: 12 },
          callbacks: {
            label: (ctx) => ` Amount: ${FinSight.money(ctx.raw)}`,
          },
        },
      },
      scales: {
        y: {
          beginAtZero: true,
          grid: {
            color: "rgba(226, 232, 240, 0.8)",
          },
          ticks: {
<<<<<<< HEAD
            font: { family: "DM Sans", size: 11 },
=======
            autoSkip: true,
            maxTicksLimit: cfg.cashflowYMaxTicks,
            font: { family: "DM Sans", size: cfg.cashflowYFont },
>>>>>>> dev
            color: "#64748b",
            callback: (val) => FinSight.money(val),
          },
        },
        x: {
          grid: {
            display: false,
          },
          ticks: {
<<<<<<< HEAD
            font: { family: "Manrope", size: 12, weight: "700" },
=======
            autoSkip: true,
            maxTicksLimit: cfg.cashflowXMaxTicks,
            maxRotation: 0,
            font: { family: "Manrope", size: cfg.cashflowXFont, weight: "700" },
>>>>>>> dev
            color: "#0f172a",
          },
        },
      },
    },
  });
}

/* =========================================
   Render All 8 Transaction Types Distribution Chart
========================================= */
function renderAllTypesChart(data) {
  const canvas = analytics$("allTypesChart");
  if (!canvas) return;

  if (allTypesChartInstance) {
    allTypesChartInstance.destroy();
    allTypesChartInstance = null;
  }

  const typeBreakdown = data.type_breakdown || {};
  const types = Object.keys(TYPE_CONFIG);

  const labels = types.map((type) => TYPE_CONFIG[type].label);
  const values = types.map((type) => Number(typeBreakdown[type] || 0));
  const colors = types.map((type) => TYPE_CONFIG[type].color);

<<<<<<< HEAD
=======
  const cfg = getAnalyticsChartViewportConfig();

>>>>>>> dev
  allTypesChartInstance = new Chart(canvas, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Volume",
          data: values,
          backgroundColor: colors,
          borderRadius: 6,
          barPercentage: 0.65,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: false,
<<<<<<< HEAD
=======
          position: "bottom",
>>>>>>> dev
        },
        tooltip: {
          backgroundColor: "#0f172a",
          padding: 12,
          cornerRadius: 10,
          titleFont: { family: "Manrope", size: 13, weight: "700" },
          bodyFont: { family: "DM Sans", size: 12 },
          callbacks: {
            label: (ctx) => ` Total Volume: ${FinSight.money(ctx.raw)}`,
          },
        },
      },
      scales: {
        x: {
          beginAtZero: true,
          grid: {
            color: "rgba(226, 232, 240, 0.8)",
          },
          ticks: {
<<<<<<< HEAD
            font: { family: "DM Sans", size: 11 },
=======
            autoSkip: true,
            maxTicksLimit: cfg.allTypesXMaxTicks,
            maxRotation: 0,
            font: { family: "DM Sans", size: cfg.allTypesXFont },
>>>>>>> dev
            color: "#64748b",
            callback: (val) => FinSight.money(val),
          },
        },
        y: {
          grid: {
            display: false,
          },
          ticks: {
<<<<<<< HEAD
            font: { family: "DM Sans", size: 11.5, weight: "600" },
=======
            autoSkip: false,
            font: { family: "DM Sans", size: cfg.allTypesYFont, weight: "600" },
>>>>>>> dev
            color: "#0f172a",
          },
        },
      },
    },
  });
}

<<<<<<< HEAD
=======
function getAnalyticsChartViewportConfig() {
  const compact = window.innerWidth <= 768;
  const narrow = window.innerWidth <= 480;
  return {
    cashflowXFont: narrow ? 10 : compact ? 11 : 12,
    cashflowXMaxTicks: narrow ? 3 : undefined,
    cashflowYFont: narrow ? 9.5 : compact ? 10 : 11,
    cashflowYMaxTicks: compact ? 5 : 8,
    allTypesXFont: narrow ? 9.5 : compact ? 10 : 11,
    allTypesXMaxTicks: narrow ? 3 : compact ? 4 : 7,
    allTypesYFont: narrow ? 10 : compact ? 10.5 : 11.5,
  };
}

function syncAnalyticsChartsViewport() {
  const cfg = getAnalyticsChartViewportConfig();
  if (cashflowChartInstance) {
    cashflowChartInstance.options.scales.y.ticks.autoSkip = true;
    cashflowChartInstance.options.scales.y.ticks.maxTicksLimit = cfg.cashflowYMaxTicks;
    cashflowChartInstance.options.scales.y.ticks.font.size = cfg.cashflowYFont;
    cashflowChartInstance.options.scales.x.ticks.autoSkip = true;
    cashflowChartInstance.options.scales.x.ticks.maxTicksLimit = cfg.cashflowXMaxTicks;
    cashflowChartInstance.options.scales.x.ticks.font.size = cfg.cashflowXFont;
    cashflowChartInstance.resize();
    cashflowChartInstance.update("none");
  }
  if (allTypesChartInstance) {
    allTypesChartInstance.options.scales.x.ticks.autoSkip = true;
    allTypesChartInstance.options.scales.x.ticks.maxTicksLimit = cfg.allTypesXMaxTicks;
    allTypesChartInstance.options.scales.x.ticks.font.size = cfg.allTypesXFont;
    allTypesChartInstance.options.scales.y.ticks.font.size = cfg.allTypesYFont;
    allTypesChartInstance.resize();
    allTypesChartInstance.update("none");
  }
  [outflowChartInstance, inflowChartInstance].forEach((chart) => {
    if (chart) {
      chart.resize();
      chart.update("none");
    }
  });
}

>>>>>>> dev
/* =========================================
   Render Types & Dynamic Categories Explorer Table
========================================= */
function renderTypesTable(data, filter = "all") {
  const tbody = analytics$("typeBreakdownTableBody");
  if (!tbody) return;

  let items = data.type_details || [];

  // Fallback if type_details was not returned directly
  if (items.length === 0) {
    const typeBreakdown = data.type_breakdown || {};
    items = Object.keys(TYPE_CONFIG).map((type) => {
      const cfg = TYPE_CONFIG[type];
      const cats = type === "expense" ? (data.category_breakdown || {}) : {};
      return {
        type,
        stream: cfg.stream,
        total: Number(typeBreakdown[type] || 0),
        count: 0,
        categories: cats,
      };
    });
  }

  const filteredItems = items.filter((item) => {
    if (filter === "inflow") return item.stream === "inflow";
    if (filter === "outflow") return item.stream === "outflow";
    return true;
  });

  const totalInflow = Number(data.total_cash_inflow || 0);
  const totalOutflow = Number(data.total_cash_outflow || 0);

  if (filteredItems.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="6" class="empty">
          <div class="empty-state">
            <div class="empty-icon-wrap"><i data-lucide="layers"></i></div>
            <div>No matching transaction types</div>
            <p>No transactions found for the selected filter.</p>
          </div>
        </td>
      </tr>
    `;
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
    return;
  }

  tbody.innerHTML = filteredItems
    .map((item) => {
      const cfg = TYPE_CONFIG[item.type] || {
        label: item.type,
        stream: item.stream,
        color: "#64748b",
        bg: "#f1f5f9",
        icon: "circle",
        description: "",
      };
      const streamBadge =
        item.stream === "inflow"
          ? '<span class="stream-pill inflow"><span class="dot"></span>Cash Inflow</span>'
          : '<span class="stream-pill outflow"><span class="dot"></span>Cash Outflow</span>';

      const baseTotal = item.stream === "inflow" ? totalInflow : totalOutflow;
<<<<<<< HEAD
      const sharePct =
        baseTotal > 0 ? ((item.total / baseTotal) * 100).toFixed(1) + "%" : "0.0%";
=======
      const pctNum = baseTotal > 0 ? Math.max(0, Math.min(100, (item.total / baseTotal) * 100)) : 0;
      const sharePct = pctNum.toFixed(1) + "%";
>>>>>>> dev

      const categoryEntries = Object.entries(item.categories || {}).filter(
        ([, amt]) => Number(amt) > 0
      );

      const categoryTagsHtml =
        categoryEntries.length > 0
          ? categoryEntries
              .map(
                ([cat, amt]) =>
                  `<span class="category-tag">${cat}: <strong>${FinSight.money(amt)}</strong></span>`
              )
              .join("")
          : '<span class="category-tag" style="color:var(--muted);background:transparent;border:0;">None recorded</span>';

      return `
        <tr>
          <td>${streamBadge}</td>
          <td>
            <div class="type-cell">
              <div class="type-icon-box" style="background:${cfg.bg};color:${cfg.color}">
                <i data-lucide="${cfg.icon}"></i>
              </div>
              <div class="type-details-wrap">
                <span class="type-title">${cfg.label}</span>
                <span class="type-desc">${cfg.description}</span>
              </div>
            </div>
          </td>
          <td><span class="amount-cell">${FinSight.money(item.total)}</span></td>
          <td><span class="count-badge">${item.count || 0} txn${item.count === 1 ? '' : 's'}</span></td>
          <td>
            <div class="share-cell">
              <div class="share-bar-track">
                <div class="share-bar-fill" style="width: ${sharePct}; background: ${cfg.color}"></div>
              </div>
              <span class="share-text">${sharePct}</span>
            </div>
          </td>
          <td>
            <div class="category-tags">
              ${categoryTagsHtml}
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  if (window.lucide && typeof window.lucide.createIcons === "function") {
    window.lucide.createIcons();
  }
}

/* =========================================
   Load Analytics Handler
========================================= */
async function loadAnalytics() {
  const month = analytics$("analyticsMonth").value;
  try {
    const data = await FinSight.api(`/dashboard?month=${month}`);
    currentAnalyticsData = data;

    // 1. Render Top KPI Stat cards
    renderStats(data);

    // 2. Render Outflow categories (expenses, investments, loan repaid, loan given)
    const outflowCats = data.outflow_categories || data.category_breakdown || {};
    renderCategorySection(
      "outflowCategoryChart",
      "outflowCategoriesList",
      "outflowTotalBadge",
      outflowCats,
<<<<<<< HEAD
      data.total_cash_outflow || data.total_expenses,
=======
      data.total_cash_outflow ?? data.total_expenses ?? 0,
>>>>>>> dev
      "No cash outflows recorded this month.",
      true
    );

    // 3. Render Inflow categories (income, investment returns, loans taken & collected)
    const inflowCats = data.inflow_categories || {};
    renderCategorySection(
      "inflowCategoryChart",
      "inflowCategoriesList",
      "inflowTotalBadge",
      inflowCats,
<<<<<<< HEAD
      data.total_cash_inflow || data.total_income,
=======
      data.total_cash_inflow ?? data.total_income ?? 0,
>>>>>>> dev
      "No cash inflows recorded this month.",
      false
    );

    // 4. Render Cash Flow stream comparison bar chart
    renderCashflowComparison(data);

    // 5. Render All 8 transaction types distribution bar chart
    renderAllTypesChart(data);

    // 6. Render Dynamic Types & Categories Explorer Table
    renderTypesTable(data, currentFilter);

    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  } catch (error) {
    FinSight.toast(error.message);
  }
}

/* =========================================
   Period Navigation & Month Shift
========================================= */
function shiftMonth(offset) {
  const input = analytics$("analyticsMonth");
  if (!input) return;
  const current = input.value || currentMonthValue();
  const [yearStr, monthStr] = current.split("-");
  const d = new Date(parseInt(yearStr, 10), parseInt(monthStr, 10) - 1 + offset, 1);
  input.value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
  void loadAnalytics();
}

/* =========================================
   Event Bindings & Initialization
========================================= */
const monthInput = analytics$("analyticsMonth");
monthInput.value = currentMonthValue();
monthInput.addEventListener("change", () => void loadAnalytics());

analytics$("prevMonthBtn")?.addEventListener("click", () => shiftMonth(-1));
analytics$("nextMonthBtn")?.addEventListener("click", () => shiftMonth(1));

// Filter pills binding
const filterContainer = analytics$("typeFilters");
if (filterContainer) {
  filterContainer.addEventListener("click", (event) => {
    const target = event.target.closest(".filter-pill");
    if (!target) return;

    filterContainer.querySelectorAll(".filter-pill").forEach((pill) => {
      pill.classList.remove("active");
    });
    target.classList.add("active");

    currentFilter = target.getAttribute("data-filter") || "all";
    if (currentAnalyticsData) {
      renderTypesTable(currentAnalyticsData, currentFilter);
    }
  });
}

<<<<<<< HEAD
=======
let analyticsChartResizeTimer = null;
const onAnalyticsViewportChange = () => {
  window.clearTimeout(analyticsChartResizeTimer);
  analyticsChartResizeTimer = window.setTimeout(syncAnalyticsChartsViewport, 120);
};
window.addEventListener("resize", onAnalyticsViewportChange);
window.addEventListener("orientationchange", onAnalyticsViewportChange);

>>>>>>> dev
void loadAnalytics();
