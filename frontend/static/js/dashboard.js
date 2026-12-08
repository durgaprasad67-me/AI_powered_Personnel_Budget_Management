
"use strict";

/* =========================================
   FinSight AI - Dashboard JavaScript
   Functional buttons, charts, navigation
========================================= */

const API_BASE_URL = window.FINSIGHT_API_URL || "/api/v1";

const currency = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 2,
});

const currentMonth = () => {
  const date = new Date();

  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
};

let selectedMonth = currentMonth();
let selectedChartPeriod = 6;

let cashflowChartInstance = null;
let spendingChartInstance = null;
let dashboardData = null;
let toastTimeout = null;
const NOTIFICATION_STORAGE_KEY = "finsight.dashboard.notifications";
let notifications = [];

let selectedCashflowView = "all_types";
let selectedPieView = "all_types";
let cashflowHistoryCache = [];

const OVERVIEW_TRANSACTION_TYPES = [
  { key: "income", label: "Income", color: "#10b981" },
  { key: "expense", label: "Expenses", color: "#f43f5e" },
  { key: "investment", label: "Investments", color: "#8b5cf6" },
  { key: "investment_return", label: "Investment Returns", color: "#3b82f6" },
  { key: "loan_taken", label: "Loans Borrowed", color: "#f59e0b" },
  { key: "loan_repaid", label: "Loans Repaid", color: "#ec4899" },
  { key: "loan_given", label: "Loans Lent", color: "#06b6d4" },
  { key: "loan_collected", label: "Loans Collected", color: "#6366f1" },
];

const OVERVIEW_CHART_COLORS = [
  "#10b981", // vibrant emerald green
  "#f43f5e", // vibrant rose / coral
  "#3b82f6", // vibrant electric blue
  "#8b5cf6", // vibrant royal violet
  "#f59e0b", // vibrant warm amber
  "#06b6d4", // vibrant cyan / teal
  "#ec4899", // vibrant hot pink
  "#6366f1", // vibrant deep indigo
  "#84cc16", // vibrant bright lime
  "#f97316", // vibrant bright orange
  "#14b8a6", // vibrant teal
  "#0ea5e9", // vibrant sky blue
];

/* =========================================
   DOM Utilities
========================================= */

const getElement = (id) => document.getElementById(id);

const setText = (id, value) => {
  const element = getElement(id);

  if (element) {
    element.textContent = value;
  }
};

function readNotifications() {
  try {
    const stored = JSON.parse(localStorage.getItem(NOTIFICATION_STORAGE_KEY) || "[]");
    return Array.isArray(stored) ? stored : [];
  } catch (error) {
    console.warn("Unable to read stored notifications:", error);
    return [];
  }
}

function saveNotifications() {
  localStorage.setItem(NOTIFICATION_STORAGE_KEY, JSON.stringify(notifications));
}

function updateNotificationCount() {
  const badge = getElement("notificationCount");
  if (!badge) return;
  const unread = notifications.filter((item) => !item.seen).length;
  badge.textContent = String(unread);
  badge.hidden = unread === 0;
  getElement("notifyBtn")?.classList.toggle("has-notifications", unread > 0);
}

function renderNotifications() {
  const list = getElement("notificationList");
  if (!list) return;
  list.replaceChildren();
  if (!notifications.length) {
    list.innerHTML = '<div class="notification-empty"><i data-lucide="bell-off"></i><strong>No alerts</strong><span>You have no budget alerts right now.</span></div>';
  } else {
    notifications.slice().reverse().forEach((notification) => {
      const item = document.createElement("article");
      item.className = `notification-item${notification.seen ? " seen" : ""}`;
      item.innerHTML = `<label class="notification-check"><input type="checkbox" data-notification-id="${notification.id}" aria-label="Select notification"></label><div class="notification-icon"><i data-lucide="${notification.severity === "danger" ? "triangle-alert" : "bell-ring"}"></i></div><div class="notification-copy"><strong>${notification.title}</strong><p>${notification.message}</p><small>${notification.seen ? "Seen" : "New"} · ${notification.createdAt}</small></div><button class="notification-delete" type="button" aria-label="Delete notification"><i data-lucide="trash-2"></i></button>`;
      item.querySelector(".notification-delete").addEventListener("click", () => {
        notifications = notifications.filter((entry) => entry.id !== notification.id);
        saveNotifications();
        renderNotifications();
        updateNotificationCount();
      });
      list.appendChild(item);
    });
  }
  if (window.lucide) window.lucide.createIcons();
}

async function addBudgetNotifications(data) {
  const thresholds = [50, 75, 100];
  const existing = new Set(notifications.map((item) => item.id));
  await Promise.all((data.budgets || []).map(async (budget) => {
    try {
      const response = await fetch(`${API_BASE_URL}/budgets/${encodeURIComponent(budget.id)}/progress`, {
        credentials: "include"
      });
      if (response.status === 401) {
        if (window.FinSightApi) window.FinSightApi.handleUnauthorized();
        return;
      }
      if (!response.ok) return;
      const usage = await response.json();
      thresholds.forEach((threshold) => {
        const id = `${budget.id}:${data.month}:${threshold}`;
        if (Number(usage.percentage_used) >= threshold && !existing.has(id)) {
          notifications.push({
            id,
            seen: false,
            severity: threshold === 100 ? "danger" : "warning",
            title: `${budget.category || "Budget"} reached ${threshold}%`,
            message: `${amount(usage.spent_amount)} used of ${amount(usage.budget_amount)}. ${threshold === 100 ? "The budget limit has been reached." : "Review your spending to stay within the limit."}`,
            createdAt: new Date().toLocaleString("en-IN"),
          });
          existing.add(id);
        }
      });
    } catch (error) {
      console.warn("Unable to load budget alert:", error);
    }
  }));
  saveNotifications();
  updateNotificationCount();
}

const amount = (value) => currency.format(Number(value || 0));

/* =========================================
   Toast Notifications
========================================= */

<<<<<<< HEAD
=======
function positionDashboardToastAvoidingFocus(toast) {
  if (!toast) return;
  toast.classList.remove("at-top");
  toast.style.maxHeight = "";
  const vv = window.visualViewport;
  const vvTop = vv ? vv.offsetTop : 0;
  const vvH = vv ? vv.height : window.innerHeight;
  const pad = 12;
  toast.style.maxHeight = `${Math.max(120, Math.floor(vvH - pad * 2))}px`;

  const active = document.activeElement;
  if (!active || (!["INPUT", "TEXTAREA", "SELECT"].includes(active.tagName) && !active.isContentEditable)) {
    return;
  }
  const activeRect = active.getBoundingClientRect();
  if (activeRect.width === 0 && activeRect.height === 0) return;

  const boxRect = toast.getBoundingClientRect();
  const overlaps = !(boxRect.bottom + 8 <= activeRect.top || boxRect.top - 8 >= activeRect.bottom);
  if (!overlaps) return;

  const spaceAbove = Math.max(0, activeRect.top - vvTop - pad * 2);
  const spaceBelow = Math.max(0, (vvTop + vvH) - activeRect.bottom - pad * 2);
  if (spaceAbove > spaceBelow && spaceAbove >= 60) {
    toast.classList.add("at-top");
    toast.style.maxHeight = `${Math.floor(spaceAbove)}px`;
  }
}

>>>>>>> dev
function showToast(message) {
  const toast = getElement("toast");

  if (!toast) {
    alert(message);
    return;
  }

  if (!toast._hasDismissListener) {
    toast._hasDismissListener = true;
    toast.style.cursor = "pointer";
    toast.addEventListener("click", () => {
<<<<<<< HEAD
      toast.classList.remove("show", "error");
      clearTimeout(toastTimeout);
    });
=======
      toast.classList.remove("show", "error", "at-top");
      clearTimeout(toastTimeout);
    });
    const syncToast = () => {
      if (toast.classList.contains("show")) positionDashboardToastAvoidingFocus(toast);
    };
    document.addEventListener("focusin", syncToast);
    window.addEventListener("resize", syncToast);
    if (window.visualViewport) window.visualViewport.addEventListener("resize", syncToast);
>>>>>>> dev
  }

  toast.textContent = message;
  toast.classList.add("error");
  toast.setAttribute("role", "alert");
  toast.classList.add("show");
<<<<<<< HEAD
=======
  positionDashboardToastAvoidingFocus(toast);
>>>>>>> dev

  clearTimeout(toastTimeout);

  toastTimeout = setTimeout(() => {
<<<<<<< HEAD
    toast.classList.remove("show", "error");
=======
    toast.classList.remove("show", "error", "at-top");
>>>>>>> dev
  }, 6500);
}

/* =========================================
   Dynamic Greeting
========================================= */

function updateGreeting() {
  const hour = new Date().getHours();

  let greeting = "Good evening";

  if (hour < 12) {
    greeting = "Good morning";
  } else if (hour < 17) {
    greeting = "Good afternoon";
  }

  const nameElement = document.querySelector("[data-user-name]");
  const domName = nameElement?.textContent.trim();
  const cachedName = localStorage.getItem("finsight_user_name");
  const userName = (domName && domName !== "Personal account") ? domName : (cachedName || "Personal account");

  setText(
    "greetingTitle",
    userName && userName !== "Personal account"
      ? `${greeting}, ${userName}`
      : `${greeting} — here's your financial snapshot`,
  );

  document.querySelectorAll("[data-user-initial]").forEach((element) => {
    element.textContent = userName.charAt(0).toUpperCase();
  });
}

/* =========================================
   Month Formatting
========================================= */

function getMonthLabel(month) {
  return new Date(`${month}-01T00:00:00`).toLocaleDateString(
    "en-IN",
    {
      month: "long",
      year: "numeric",
    },
  );
}

/* =========================================
   Render Financial Summary
========================================= */

function renderSummary(summary) {
  const income = Number(summary.total_income || 0);
  const expenses = Number(summary.total_expenses || 0);

  const invested = Number(
    summary.investments?.net_invested || 0,
  );

  const balance = Number(summary.balance || 0);
  const availableCash = Number(summary.net_cash_flow ?? balance);
  const cashIn = income
    + Number(summary.investments?.returned || 0)
    + Number(summary.loans?.borrowed || 0)
    + Number(summary.loans?.collected || 0);
  const cashOut = expenses
    + Number(summary.investments?.invested || 0)
    + Number(summary.loans?.repaid || 0)
    + Number(summary.loans?.lent || 0);
  const loanCashOut = Number(summary.loans?.repaid || 0)
    + Number(summary.loans?.lent || 0);
  const investmentCashOut = Number(summary.investments?.invested || 0);

  const netLoanCashFlow = Number(summary.loans?.borrowed || 0)
    + Number(summary.loans?.collected || 0)
    - Number(summary.loans?.repaid || 0)
    - Number(summary.loans?.lent || 0);

  const denominator = income || 1;

  setText("availableValue", amount(availableCash));
  setText("incomeValue", amount(income));
  setText("expenseValue", amount(expenses));
  setText("investmentValue", amount(invested));
  setText("loanValue", amount(netLoanCashFlow));
  setText("allocatedValue", amount(summary.allocated_budget || 0));
  setText("availableAllocatedValue", amount(summary.available_allocated_budget || 0));

  setText(
    "savingRate",
    `${Math.max(0, (balance / denominator) * 100).toFixed(1)}%`,
  );

  setText(
    "spentPercent",
    `${cashIn > 0 ? Math.round(((expenses + loanCashOut) / cashIn) * 100) : 0}%`,
  );

  setText(
    "investedPercent",
    `${cashIn > 0 ? Math.round((investmentCashOut / cashIn) * 100) : 0}%`,
  );

  setText(
    "availablePercent",
    `${cashIn > 0 ? Math.max(0, Math.round((availableCash / cashIn) * 100)) : 0}%`,
  );

  const monthLabel = getMonthLabel(summary.month || selectedMonth);

  setText("periodText", monthLabel);
  setText("dateLabel", monthLabel);

  renderHeroProgress(expenses, Number(summary.investments?.invested || 0), availableCash, cashIn, cashOut);
}

/* =========================================
   Category Legend
========================================= */

function renderCategoryLegend(entries, colors = []) {
  const legend = getElement("categoryLegend");

  if (!legend) return;

  legend.replaceChildren();

  const list = Array.isArray(entries) ? entries : Object.entries(entries || {});

  if (!list.length) {
    legend.textContent = "No data recorded for this view.";
    return;
  }

  list.forEach(([category, total], index) => {
    const item = document.createElement("div");
    const marker = document.createElement("i");
    const label = document.createElement("span");
    const value = document.createElement("b");

    item.className = "legend-row";
    const color = colors[index % colors.length] || "#10b981";
    marker.style.backgroundColor = color;
    marker.style.boxShadow = `0 0 0 2px ${color}33`;
    label.textContent = category;
    value.textContent = amount(total);

    item.append(marker, label, value);

    legend.appendChild(item);
  });
}

/* =========================================
   Hero Progress Bar
========================================= */

function renderHeroProgress(expenses, invested, balance, cashIn, cashOut) {
  const progress = document.querySelector(".hero-progress");

  if (!progress) return;

  const totalCashIn = cashIn || 1;
  const loanCashOut = Math.max(0, cashOut - expenses - invested);

  const spentPercentage = Math.max(
    0,
    Math.min(100, ((expenses + loanCashOut) / totalCashIn) * 100),
  );

  const investedPercentage = Math.max(
    0,
    Math.min(100 - spentPercentage, (invested / totalCashIn) * 100),
  );

  const availablePercentage = Math.max(
    0,
    Math.min(100 - spentPercentage - investedPercentage, Math.max(0, (balance / totalCashIn) * 100)),
  );

  const spans = progress.querySelectorAll("span");

  if (spans.length >= 3) {
    spans[0].style.width = `${spentPercentage}%`;
    spans[1].style.width = `${investedPercentage}%`;
    spans[2].style.width = `${availablePercentage}%`;
  }
}

/* =========================================
   Chart Rendering
========================================= */

function renderCashflowChart(labels, historyData) {
  const canvas = getElement("cashflowChart");

  if (!canvas || !window.Chart) return;

  if (cashflowChartInstance) {
    cashflowChartInstance.destroy();
    cashflowChartInstance = null;
  }

  let datasets = [];

  if (selectedCashflowView === "all_types") {
    // Generate datasets for all 8 transaction types using Overview palette
    datasets = OVERVIEW_TRANSACTION_TYPES.map((typeObj) => ({
      label: typeObj.label,
      data: historyData.map((item) => {
        if (!item || typeof item !== "object") return 0;
        if (item.type_breakdown && item.type_breakdown[typeObj.key] !== undefined) {
          return Number(item.type_breakdown[typeObj.key] || 0);
        }
        if (typeObj.key === "income") return Number(item.total_income || 0);
        if (typeObj.key === "expense") return Number(item.total_expenses || 0);
        if (typeObj.key === "investment") return Number(item.investments?.invested || 0);
        if (typeObj.key === "investment_return") return Number(item.investments?.returned || 0);
        if (typeObj.key === "loan_taken") return Number(item.loans?.borrowed || 0);
        if (typeObj.key === "loan_repaid") return Number(item.loans?.repaid || 0);
        if (typeObj.key === "loan_given") return Number(item.loans?.lent || 0);
        if (typeObj.key === "loan_collected") return Number(item.loans?.collected || 0);
        return 0;
      }),
      backgroundColor: typeObj.color,
      borderRadius: 4,
    }));

    // Keep active datasets that have values, or fallback to first two
    const active = datasets.filter((ds) => ds.data.some((val) => val > 0));
    datasets = active.length > 0 ? active : datasets.slice(0, 2);

  } else if (selectedCashflowView === "cash_flow") {
    datasets = [
      {
        label: "Cash Inflow",
        data: historyData.map((item) => Number(item?.total_cash_inflow ?? item?.total_income ?? 0)),
        backgroundColor: "#10b981",
        borderRadius: 4,
      },
      {
        label: "Cash Outflow",
        data: historyData.map((item) => Number(item?.total_cash_outflow ?? item?.total_expenses ?? 0)),
        backgroundColor: "#f43f5e",
        borderRadius: 4,
      },
      {
        label: "Net Cash Flow",
        data: historyData.map((item) => Number(item?.net_cash_flow ?? (Number(item?.total_income || 0) - Number(item?.total_expenses || 0)))),
        backgroundColor: "#3b82f6",
        borderRadius: 4,
      },
    ];
  } else {
    // income_expense
    datasets = [
      {
        label: "Income",
        data: historyData.map((item) => Number(item?.total_income ?? 0)),
        backgroundColor: "#10b981",
        borderRadius: 4,
      },
      {
        label: "Expenses",
        data: historyData.map((item) => Number(item?.total_expenses ?? 0)),
        backgroundColor: "#f43f5e",
        borderRadius: 4,
      },
    ];
  }

<<<<<<< HEAD
=======
  const cfg = getDashboardChartResponsiveConfig();

>>>>>>> dev
  cashflowChartInstance = new Chart(canvas, {
    type: "bar",

    data: {
      labels,
      datasets,
    },

    options: {
      responsive: true,
      maintainAspectRatio: false,

      interaction: {
        intersect: false,
        mode: "index",
      },

      plugins: {
        legend: {
          position: "bottom",
          labels: {
<<<<<<< HEAD
            font: { family: "DM Sans", size: 11 },
            color: "#56636d",
            usePointStyle: true,
            boxWidth: 8,
=======
            font: { family: "DM Sans", size: cfg.legendFontSize },
            color: "#56636d",
            usePointStyle: true,
            boxWidth: cfg.legendBoxWidth,
            padding: cfg.legendPadding,
>>>>>>> dev
          },
        },

        tooltip: {
          backgroundColor: "#111c2a",
          padding: 10,
          cornerRadius: 8,
          titleFont: { family: "Manrope", size: 12, weight: "700" },
          bodyFont: { family: "DM Sans", size: 11 },
          callbacks: {
            label(context) {
              return `${context.dataset.label}: ${amount(context.raw)}`;
            },
          },
        },
      },

      scales: {
        y: {
          beginAtZero: true,
          grid: {
            color: "rgba(224, 231, 230, 0.7)",
          },
          ticks: {
<<<<<<< HEAD
            font: { family: "DM Sans", size: 11 },
=======
            autoSkip: true,
            maxTicksLimit: cfg.yMaxTicksLimit,
            font: { family: "DM Sans", size: cfg.yTickFontSize },
>>>>>>> dev
            color: "#7f8b96",
            callback(value) {
              return currency.format(value);
            },
          },
        },
        x: {
          grid: {
            display: false,
          },
          ticks: {
<<<<<<< HEAD
            font: { family: "Manrope", size: 11, weight: "600" },
=======
            autoSkip: true,
            maxTicksLimit: cfg.xMaxTicksLimit,
            maxRotation: cfg.xMaxRotation,
            font: { family: "Manrope", size: cfg.xTickFontSize, weight: "600" },
>>>>>>> dev
            color: "#17202d",
          },
        },
      },
    },
  });
}

<<<<<<< HEAD
=======
function getDashboardChartResponsiveConfig() {
  const compact = window.innerWidth <= 768;
  const narrow = window.innerWidth <= 480;
  return {
    legendFontSize: compact ? 10 : 11,
    legendBoxWidth: compact ? 7 : 8,
    legendPadding: compact ? 10 : 12,
    yTickFontSize: narrow ? 9.5 : compact ? 10 : 11,
    yMaxTicksLimit: compact ? 5 : 8,
    xTickFontSize: narrow ? 9.5 : compact ? 10 : 11,
    xMaxTicksLimit: narrow ? 4 : compact ? 6 : undefined,
    xMaxRotation: compact ? 30 : 0,
  };
}

function syncDashboardChartsViewport() {
  if (cashflowChartInstance) {
    const cfg = getDashboardChartResponsiveConfig();
    const { legend } = cashflowChartInstance.options.plugins;
    const { x, y } = cashflowChartInstance.options.scales;
    legend.position = "bottom";
    legend.labels.font.size = cfg.legendFontSize;
    legend.labels.boxWidth = cfg.legendBoxWidth;
    legend.labels.padding = cfg.legendPadding;
    y.ticks.autoSkip = true;
    y.ticks.maxTicksLimit = cfg.yMaxTicksLimit;
    y.ticks.font.size = cfg.yTickFontSize;
    x.ticks.autoSkip = true;
    x.ticks.maxTicksLimit = cfg.xMaxTicksLimit;
    x.ticks.maxRotation = cfg.xMaxRotation;
    x.ticks.font.size = cfg.xTickFontSize;
    cashflowChartInstance.resize();
    cashflowChartInstance.update("none");
  }
  if (spendingChartInstance) {
    spendingChartInstance.resize();
    spendingChartInstance.update("none");
  }
}

>>>>>>> dev
/* =========================================
   Spending & Distribution Doughnut Chart
========================================= */

function renderSpendingChart(summary = dashboardData) {
  const canvas = getElement("spendingChart");

  if (!canvas || !window.Chart || !summary) return;

  if (spendingChartInstance) {
    spendingChartInstance.destroy();
    spendingChartInstance = null;
  }

  const titleEl = getElement("pieChartTitle");
  const subEl = getElement("pieChartSubtitle");
  const centerTotalEl = getElement("categoryTotal");
  const centerLabelEl = getElement("categoryLabel");

  let entries = [];
  let colors = [];
  let totalAmount = 0;
  let centerLabelText = "All transaction types";

  if (selectedPieView === "all_types") {
    if (titleEl) titleEl.textContent = "Distribution breakdown";
    if (subEl) subEl.textContent = "All financial activity types for this month";
    centerLabelText = "All transaction types";

    const typeConfig = [
      ["Income", Number(summary.type_breakdown?.income ?? summary.total_income ?? 0), "#10b981"],
      ["Expenses", Number(summary.type_breakdown?.expense ?? summary.total_expenses ?? 0), "#f43f5e"],
      ["Investments", Number(summary.type_breakdown?.investment ?? summary.investments?.invested ?? 0), "#8b5cf6"],
      ["Investment Returns", Number(summary.type_breakdown?.investment_return ?? summary.investments?.returned ?? 0), "#3b82f6"],
      ["Loans Borrowed", Number(summary.type_breakdown?.loan_taken ?? summary.loans?.borrowed ?? 0), "#f59e0b"],
      ["Loans Repaid", Number(summary.type_breakdown?.loan_repaid ?? summary.loans?.repaid ?? 0), "#ec4899"],
      ["Loans Lent", Number(summary.type_breakdown?.loan_given ?? summary.loans?.lent ?? 0), "#06b6d4"],
      ["Loans Collected", Number(summary.type_breakdown?.loan_collected ?? summary.loans?.collected ?? 0), "#6366f1"],
    ];

    const activeTypes = typeConfig.filter(([, val]) => val > 0);
    entries = activeTypes.map(([name, val]) => [name, val]);
    colors = activeTypes.map(([, , col]) => col);
    totalAmount = entries.reduce((acc, [, val]) => acc + val, 0);

  } else if (selectedPieView === "inflow_categories") {
    if (titleEl) titleEl.textContent = "Cash inflows by category";
    if (subEl) subEl.textContent = "Income, returns, borrowings & collections";
    centerLabelText = "Total inflows";

    const rawCats = summary.inflow_categories || (summary.total_income ? { Income: summary.total_income } : {});
    entries = Object.entries(rawCats).filter(([, val]) => Number(val) > 0);
<<<<<<< HEAD
    totalAmount = Number(summary.total_cash_inflow || summary.total_income || 0);
=======
    totalAmount = Number(summary.total_cash_inflow ?? summary.total_income ?? 0);
>>>>>>> dev
    colors = entries.map((_, i) => OVERVIEW_CHART_COLORS[i % OVERVIEW_CHART_COLORS.length]);

  } else {
    // outflow_categories (covers expenses, investments, repayments & lent amounts)
    if (titleEl) titleEl.textContent = "Cash outflows by category";
    if (subEl) subEl.textContent = "Expenses, investments, repayments & lent amounts";
    centerLabelText = "Total outflows";

    const rawCats = summary.outflow_categories || summary.category_breakdown || {};
    entries = Object.entries(rawCats).filter(([, val]) => Number(val) > 0);
<<<<<<< HEAD
    totalAmount = Number(summary.total_cash_outflow || summary.total_expenses || 0);
=======
    totalAmount = Number(summary.total_cash_outflow ?? summary.total_expenses ?? 0);
>>>>>>> dev
    colors = entries.map((_, i) => OVERVIEW_CHART_COLORS[i % OVERVIEW_CHART_COLORS.length]);
  }

  if (centerTotalEl) {
    centerTotalEl.textContent = amount(totalAmount);
  }
  if (centerLabelEl) {
    centerLabelEl.textContent = centerLabelText;
  }

  renderCategoryLegend(entries, colors);

  if (!entries.length) {
    return;
  }

  spendingChartInstance = new Chart(canvas, {
    type: "doughnut",

    data: {
      labels: entries.map(([category]) => category),

      datasets: [
        {
          data: entries.map(([, total]) => Number(total || 0)),
          backgroundColor: colors,
          borderWidth: 2,
          borderColor: "#ffffff",
          borderRadius: 4,
          spacing: 2,
        },
      ],
    },

    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "72%",

      plugins: {
        legend: {
          display: false,
        },

        tooltip: {
          backgroundColor: "#111c2a",
          padding: 10,
          cornerRadius: 8,
          titleFont: { family: "Manrope", size: 12, weight: "700" },
          bodyFont: { family: "DM Sans", size: 11 },
          callbacks: {
            label(context) {
              const val = context.raw || 0;
              const pct = totalAmount > 0 ? ((val / totalAmount) * 100).toFixed(1) : 0;
              return `${context.label}: ${amount(val)} (${pct}%)`;
            },
          },
        },
      },
    },
  });
}

/* =========================================
   Dashboard Lists
========================================= */

function renderDashboardLists(data) {
  renderTransactions(data.transactions || []);
  renderBudgets(data.budgets || [], data.category_breakdown || {}, data.transactions || []);
  renderGoals(data.goals || []);

  if (window.lucide) {
    window.lucide.createIcons();
  }
}

<<<<<<< HEAD
=======
const DASHBOARD_CASH_INFLOW_TYPES = new Set(["income", "investment_return", "loan_taken", "loan_collected"]);
const DASHBOARD_CASH_OUTFLOW_TYPES = new Set(["expense", "investment", "loan_repaid", "loan_given"]);
const DASHBOARD_TYPE_LABELS = {
  income: "Income",
  expense: "Expense",
  investment: "Investment",
  investment_return: "Investment return",
  loan_taken: "Loan taken",
  loan_repaid: "Loan repaid",
  loan_given: "Loan given",
  loan_collected: "Loan collected",
};
const DASHBOARD_TYPE_BADGE_CLASSES = {
  income: "badge success",
  expense: "badge danger",
  investment: "badge purple",
  investment_return: "badge info",
  loan_taken: "badge warning",
  loan_repaid: "badge pink",
  loan_given: "badge cyan",
  loan_collected: "badge indigo",
};

>>>>>>> dev
function renderTransactions(transactions) {
  const list = getElement("transactionList");

  if (!list) return;

  list.replaceChildren();

  if (!transactions.length) {
    list.textContent = "No transactions for this month.";
    return;
  }

  transactions.forEach((transaction) => {
    const item = document.createElement("div");
    const icon = document.createElement("div");
    const iconElement = document.createElement("i");
    const details = document.createElement("div");
<<<<<<< HEAD
    const name = document.createElement("div");
    const meta = document.createElement("div");
    const transactionAmount = document.createElement("div");
    const isIncome = transaction.transaction_type === "income";

    item.className = "transaction";
    icon.className = `tx-icon ${isIncome ? "blue" : "coral"}`;
    iconElement.setAttribute(
      "data-lucide",
      isIncome ? "arrow-down-left" : "arrow-up-right",
    );
    name.className = "tx-name";
    name.textContent = transaction.category || "Uncategorized";
=======
    const nameRow = document.createElement("div");
    const name = document.createElement("div");
    const typeBadge = document.createElement("span");
    const meta = document.createElement("div");
    const transactionAmount = document.createElement("div");
    const typeKey = String(transaction.transaction_type || "").toLowerCase();
    const isInflow = DASHBOARD_CASH_INFLOW_TYPES.has(typeKey)
      || (!DASHBOARD_CASH_OUTFLOW_TYPES.has(typeKey) && typeKey === "income");

    item.className = "transaction";
    icon.className = `tx-icon ${isInflow ? "green" : "coral"}`;
    iconElement.setAttribute(
      "data-lucide",
      isInflow ? "arrow-down-left" : "arrow-up-right",
    );
    nameRow.className = "tx-name-row";
    name.className = "tx-name";
    name.textContent = transaction.category || "Uncategorized";
    typeBadge.className = `tx-type-badge ${DASHBOARD_TYPE_BADGE_CLASSES[typeKey] || "badge"}`;
    typeBadge.textContent = DASHBOARD_TYPE_LABELS[typeKey] || typeKey.replaceAll("_", " ") || "Transaction";
    nameRow.append(name, typeBadge);
>>>>>>> dev
    meta.className = "tx-meta";
    meta.textContent = `${transaction.description || "Transaction"} · ${
      transaction.date || ""
    }`;
    transactionAmount.className =
<<<<<<< HEAD
      `tx-amount ${isIncome ? "income" : "expense"}`;
    transactionAmount.textContent =
      `${isIncome ? "+" : "-"}${amount(transaction.amount)}`;

    icon.appendChild(iconElement);
    details.append(name, meta);
=======
      `tx-amount ${isInflow ? "amount-inflow income" : "amount-outflow expense"}`;
    transactionAmount.textContent =
      `${isInflow ? "+" : "-"}${amount(transaction.amount)}`;

    icon.appendChild(iconElement);
    details.append(nameRow, meta);
>>>>>>> dev
    item.append(icon, details, transactionAmount);

    list.appendChild(item);
  });
}

<<<<<<< HEAD
const DASHBOARD_CASH_OUTFLOW_TYPES = new Set(["expense", "investment", "loan_repaid", "loan_given"]);

=======
>>>>>>> dev
function renderBudgets(budgets, categoryBreakdown, transactions = []) {
  const list = getElement("budgetList");

  if (!list) return;

  list.replaceChildren();

  if (!budgets.length) {
    list.textContent = "No budgets available.";
    return;
  }

  budgets.forEach((budget) => {
    const item = document.createElement("div");
    const top = document.createElement("div");
    const details = document.createElement("div");
    const name = document.createElement("div");
    const budgetAmount = document.createElement("div");
    const percentage = document.createElement("div");
    const track = document.createElement("div");
    const fill = document.createElement("span");
    const spent = transactions
      .filter((transaction) => {
        if (!DASHBOARD_CASH_OUTFLOW_TYPES.has(transaction.transaction_type)) {
          return false;
        }
        const category = String(transaction.category || "").toLowerCase();
        const budgetCategory = String(budget.category || "").toLowerCase();
        const categoryMatches = !budgetCategory || category === budgetCategory;
        const typeMatches = !budget.transaction_type
          || budget.transaction_type === "all"
          || transaction.transaction_type === budget.transaction_type;
        return categoryMatches && typeMatches;
      })
      .reduce((total, transaction) => total + Number(transaction.amount || 0), 0);
    const limit = Number(budget.amount || 0);
    const percentageUsed = limit > 0
      ? Math.min(100, (spent / limit) * 100)
      : 0;

    item.className = "budget-item";
    top.className = "budget-top";
    name.className = "budget-name";
    name.textContent = budget.category
      ? String(budget.category).replace(/\b\w/g, (c) => c.toUpperCase())
      : (budget.transaction_type === "all" ? "All cash outflows" : "All categories");
    budgetAmount.className = "budget-amount";
    budgetAmount.textContent =
      `${amount(spent)} spent of ${amount(limit)}`;
    percentage.className = "budget-percent";
    percentage.textContent = `${Math.round(percentageUsed)}%`;
    track.className = "track";
    fill.style.width = `${percentageUsed}%`;

    details.append(name, budgetAmount);
    top.append(details, percentage);
    track.appendChild(fill);
    item.append(top, track);

    list.appendChild(item);
  });
}

function renderGoals(goals) {
  const list = getElement("goalList");

  if (!list) return;

  list.replaceChildren();

  if (!goals.length) {
    list.textContent = "No financial goals available.";
    return;
  }

  goals.forEach((goal) => {
    const item = document.createElement("div");
    const icon = document.createElement("div");
    const iconElement = document.createElement("i");
    const details = document.createElement("div");
    const name = document.createElement("div");
    const money = document.createElement("div");
    const progress = document.createElement("div");
    const track = document.createElement("div");
    const fill = document.createElement("span");
    const percentage = document.createElement("small");
    const target = Number(goal.target_amount || 0);
    const current = Number(goal.current_amount || 0);
    const percentageComplete = target > 0
      ? Math.min(100, (current / target) * 100)
      : 0;

    item.className = "goal-item";
    icon.className = "goal-icon";
    iconElement.setAttribute("data-lucide", "target");
    name.className = "goal-name";
    name.textContent = goal.name || "Financial goal";
    money.className = "goal-money";
    money.textContent = `${amount(current)} / ${amount(target)}`;
    progress.className = "goal-progress";
    track.className = "track";
    fill.style.width = `${percentageComplete}%`;
    percentage.textContent = `${Math.round(percentageComplete)}%`;

    icon.appendChild(iconElement);
    track.appendChild(fill);
    progress.append(track, percentage);
    details.append(name, money, progress);
    item.append(icon, details);

    list.appendChild(item);
  });
}

/* =========================================
   API Request
========================================= */

async function fetchDashboard(month) {
  if (window.FinSightApi && typeof window.FinSightApi.get === "function") {
    try {
      return await window.FinSightApi.get(`${API_BASE_URL}/dashboard?month=${encodeURIComponent(month)}`);
    } catch (err) {
      if (err.status === 401) {
        window.FinSightApi.handleUnauthorized();
        return null;
      }
      throw err;
    }
  }

  const response = await fetch(
    `${API_BASE_URL}/dashboard?month=${encodeURIComponent(month)}`,
    { credentials: "include" }
  );

  if (response.status === 401) {
    if (window.FinSightApi && typeof window.FinSightApi.handleUnauthorized === "function") {
      window.FinSightApi.handleUnauthorized();
    } else {
      window.location.href = `/?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
    }
    return null;
  }

  if (!response.ok) {
    throw new Error(`Dashboard request failed: ${response.status}`);
  }

  return response.json();
}

/* =========================================
   Load Dashboard
========================================= */

async function loadDashboard(month = selectedMonth) {
  selectedMonth = month;

  setText("insightStatus", "Loading financial data...");

  try {
    const data = await fetchDashboard(month);
    if (!data) return;

    dashboardData = data;

    renderSummary(data);
    renderDashboardLists(data);
    await addBudgetNotifications(data);

    renderSpendingChart(data);

    setText(
      "insightStatus",
      "Your financial dashboard is updated successfully.",
    );

    await loadCashflowHistory(selectedChartPeriod);

  } catch (error) {
    console.error("Dashboard loading error:", error);

    setText(
      "insightStatus",
      "Unable to load dashboard data. Please check the backend.",
    );

    setText("availableValue", "Unavailable");

    showToast("Unable to load dashboard. Check your backend.");
  }
}

/* =========================================
   Cashflow History
   Fetch last 6 or 12 months from API
========================================= */

function shiftMonth(month, offset) {
  const [year, monthNumber] = month.split("-").map(Number);

  const date = new Date(year, monthNumber - 1 + offset, 1);

  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

function renderCashflowChartFromCache() {
  if (!cashflowHistoryCache || !cashflowHistoryCache.length) return;

  const labels = cashflowHistoryCache.map((data) =>
    new Date(`${data.month}-01T00:00:00`).toLocaleDateString(
      "en-IN",
      {
        month: "short",
        year: "2-digit",
      },
    ),
  );

  renderCashflowChart(labels, cashflowHistoryCache);
}

async function loadCashflowHistory(period = selectedChartPeriod) {
  selectedChartPeriod = Number(period);

  const months = [];

  for (let i = selectedChartPeriod - 1; i >= 0; i--) {
    months.push(shiftMonth(selectedMonth, -i));
  }

  try {
    const history = await Promise.all(
      months.map((month) => fetchDashboard(month)),
    );

    cashflowHistoryCache = history;
    renderCashflowChartFromCache();

  } catch (error) {
    console.error("Cashflow history error:", error);

    if (dashboardData) {
      cashflowHistoryCache = [dashboardData];
      renderCashflowChartFromCache();
    }
  }
}

/* =========================================
   Month Picker
========================================= */

function initializeMonthPicker() {
  const dateButton = getElement("dateBtn");

  if (!dateButton) return;

  const monthPicker = document.createElement("input");

  monthPicker.type = "month";
  monthPicker.value = selectedMonth;
  monthPicker.className = "month-picker";
  monthPicker.setAttribute("aria-label", "Select dashboard month");

  document.body.appendChild(monthPicker);

  dateButton.addEventListener("click", () => {
    monthPicker.classList.add("is-open");
    monthPicker.focus();

    if (typeof monthPicker.showPicker === "function") {
      monthPicker.showPicker();
    }
  });

  monthPicker.addEventListener("change", () => {
    if (!monthPicker.value) return;

    selectedMonth = monthPicker.value;

    monthPicker.classList.remove("is-open");

    void loadDashboard(selectedMonth);
  });

  monthPicker.addEventListener("blur", () => {
    monthPicker.classList.remove("is-open");
  });
}

/* =========================================
   Navigation Buttons
========================================= */

function navigateToPage(page) {
  const routes = {
    Transactions: "/transactions",
    Budgets: "/budgets",
    "AI Insights": "/insights",
    "AI insights": "/insights",
    "Financial Goals": "/goals",
    "Financial goals": "/goals",
    Analytics: "/analytics",
    Reports: "/reports",
    "Import data": "/imports",
    Overview: "/dashboard",
  };

  const destination = routes[page];

  if (!destination) {
    showToast("Page is not available yet.");
    return;
  }

  if (destination.startsWith("#")) {
    const section = getElement(destination.substring(1));

    if (section) {
      section.scrollIntoView({
        behavior: "smooth",
        block: "start",
      });
    }

    return;
  }

  window.location.href = destination;
}

/* =========================================
   Sidebar Navigation
========================================= */

function initializeNavigation() {
  document.querySelectorAll(".nav a[data-page]").forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();

      const page = link.dataset.page;

      navigateToPage(page);

      document.querySelectorAll(".nav a").forEach((navLink) => {
        navLink.classList.remove("active");
      });

      link.classList.add("active");

      setText("crumb", page);

      getElement("sidebar")?.classList.remove("open");
    });
  });

  document.querySelectorAll("[data-go]").forEach((button) => {
    button.addEventListener("click", () => {
      navigateToPage(button.dataset.go);
    });
  });
}

/* =========================================
   Mobile Sidebar Menu
========================================= */

function initializeMobileMenu() {
  const menuButton = getElement("menuBtn");
  const sidebar = getElement("sidebar");

  if (!menuButton || !sidebar) return;

  let backdrop = document.getElementById("sidebarBackdrop");
  if (!backdrop) {
    backdrop = document.createElement("div");
    backdrop.id = "sidebarBackdrop";
    backdrop.className = "sidebar-backdrop";
    document.body.appendChild(backdrop);
  }

<<<<<<< HEAD
  const closeSidebar = () => {
    sidebar.classList.remove("open");
    backdrop.classList.remove("active");
    document.body.classList.remove("sidebar-open");
    menuButton.setAttribute("aria-label", "Open navigation");
=======
  menuButton.setAttribute("aria-controls", "sidebar");
  menuButton.setAttribute("aria-expanded", "false");

  const closeSidebar = (returnFocus = false) => {
    sidebar.classList.remove("open");
    backdrop.classList.remove("active");
    document.body.classList.remove("sidebar-open");
    menuButton.setAttribute("aria-expanded", "false");
    menuButton.setAttribute("aria-label", "Open navigation");
    if (returnFocus) menuButton.focus();
>>>>>>> dev
  };

  if (!menuButton._hasSidebarListener) {
    menuButton._hasSidebarListener = true;
<<<<<<< HEAD
    menuButton.addEventListener("click", () => {
      const isOpen = sidebar.classList.toggle("open");
      backdrop.classList.toggle("active", isOpen);
      document.body.classList.toggle("sidebar-open", isOpen);
=======
    menuButton.addEventListener("click", (e) => {
      e.stopPropagation();
      const isOpen = sidebar.classList.toggle("open");
      backdrop.classList.toggle("active", isOpen);
      document.body.classList.toggle("sidebar-open", isOpen);
      menuButton.setAttribute("aria-expanded", isOpen ? "true" : "false");
>>>>>>> dev
      menuButton.setAttribute(
        "aria-label",
        isOpen ? "Close navigation" : "Open navigation",
      );
    });
  }

<<<<<<< HEAD
  backdrop.addEventListener("click", closeSidebar);
  sidebar.querySelectorAll(".nav a").forEach((link) => {
    link.addEventListener("click", closeSidebar);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && sidebar.classList.contains("open")) {
      closeSidebar();
    }
  });
  window.addEventListener("resize", () => {
    if (window.innerWidth > 900 && sidebar.classList.contains("open")) {
      closeSidebar();
    }
  });
=======
  backdrop.addEventListener("click", () => closeSidebar(false));
  sidebar.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => closeSidebar(false));
  });
  if (!document._hasDashboardSidebarListener) {
    document._hasDashboardSidebarListener = true;
    document.addEventListener("click", (e) => {
      if (sidebar.classList.contains("open") && !sidebar.contains(e.target) && !menuButton.contains(e.target)) {
        closeSidebar(false);
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && sidebar.classList.contains("open")) {
        closeSidebar(true);
      }
    });
    window.addEventListener("resize", () => {
      if (window.innerWidth > 900 && sidebar.classList.contains("open")) {
        closeSidebar(false);
      }
    });
  }
>>>>>>> dev
}

/* =========================================
   Notifications Button
========================================= */

function initializeNotifications() {
  const notifyButton = getElement("notifyBtn");

  if (!notifyButton) return;

  notifications = readNotifications();
  updateNotificationCount();
  notifyButton.addEventListener("click", () => {
    notifications = notifications.map((item) => ({ ...item, seen: true }));
    saveNotifications();
    updateNotificationCount();
    renderNotifications();
    getElement("notificationModal").hidden = false;
  });
  getElement("closeNotifications")?.addEventListener("click", () => {
    getElement("notificationModal").hidden = true;
  });
  getElement("notificationModal")?.addEventListener("click", (event) => {
    if (event.target === getElement("notificationModal")) getElement("notificationModal").hidden = true;
  });
  getElement("selectAllNotifications")?.addEventListener("change", (event) => {
    document.querySelectorAll("#notificationList input[data-notification-id]").forEach((input) => {
      input.checked = event.target.checked;
    });
  });
  getElement("deleteSelectedNotifications")?.addEventListener("click", () => {
    const selected = new Set(
      [...document.querySelectorAll("#notificationList input[data-notification-id]:checked")]
        .map((input) => input.dataset.notificationId),
    );
    notifications = notifications.filter((item) => !selected.has(item.id));
    saveNotifications();
    renderNotifications();
    updateNotificationCount();
    const selectAll = getElement("selectAllNotifications");
    if (selectAll) selectAll.checked = false;
  });
}

/* =========================================
   Profile Button
========================================= */

function initializeProfileButton() {
  // Handled globally by FinSightApi.syncUserProfile()
}

/* =========================================
   Chart Controls (Period & View Modes)
========================================= */

function initializeChartControls() {
  const periodSelect = getElement("chartPeriod");

  if (periodSelect) {
    periodSelect.value = String(selectedChartPeriod);

    periodSelect.addEventListener("change", () => {
      const period = Number(periodSelect.value);

      if (![6, 12].includes(period)) {
        return;
      }

      void loadCashflowHistory(period);
    });
  }

  const cashflowViewSelect = getElement("cashflowViewMode");

  if (cashflowViewSelect) {
    cashflowViewSelect.value = selectedCashflowView;

    cashflowViewSelect.addEventListener("change", () => {
      selectedCashflowView = cashflowViewSelect.value;
      renderCashflowChartFromCache();
    });
  }

  const pieViewSelect = getElement("pieViewMode");

  if (pieViewSelect) {
    pieViewSelect.value = selectedPieView;

    pieViewSelect.addEventListener("change", () => {
      selectedPieView = pieViewSelect.value;
      if (dashboardData) {
        renderSpendingChart(dashboardData);
      }
    });
  }
}

/* =========================================
   CSV Report Export
========================================= */

function exportDashboardCSV() {
  if (!dashboardData) {
    showToast("Dashboard data is not available yet.");
    return;
  }

  const rows = [
    ["FinSight AI Financial Report"],
    ["Month", dashboardData.month || selectedMonth],
    [],
    ["Financial Summary"],
    ["Total Income", dashboardData.total_income || 0],
    ["Total Expenses", dashboardData.total_expenses || 0],
    ["Balance", dashboardData.balance || 0],
    [
      "Investments",
      dashboardData.investments?.net_invested || 0,
    ],
    ["Loan Payments", dashboardData.loans?.repaid || 0],
    [],
    ["Transactions"],
    ["Category", "Amount", "Date"],
  ];

  (dashboardData.transactions || []).forEach((transaction) => {
    rows.push([
      transaction.category || "Uncategorized",
      transaction.amount || 0,
      transaction.date || "",
    ]);
  });

  rows.push([], ["Budgets"]);
  rows.push(["Category", "Amount"]);

  (dashboardData.budgets || []).forEach((budget) => {
    rows.push([
      budget.category || "All categories",
      budget.amount || 0,
    ]);
  });

  rows.push([]);
  rows.push(["Financial Goals"]);
  rows.push(["Goal", "Current Amount", "Target Amount"]);

  (dashboardData.goals || []).forEach((goal) => {
    rows.push([
      goal.name || "",
      goal.current_amount || 0,
      goal.target_amount || 0,
    ]);
  });

  const csvContent = rows
    .map((row) =>
      row
        .map((value) => {
          const text = String(value ?? "");

          return `"${text.replace(/"/g, '""')}"`;
        })
        .join(","),
    )
    .join("\n");

  const blob = new Blob(
    ["\uFEFF" + csvContent],
    { type: "text/csv;charset=utf-8;" },
  );

  const url = URL.createObjectURL(blob);

  const link = document.createElement("a");

  link.href = url;

  link.download =
    `FinSight_Report_${dashboardData.month || selectedMonth}.csv`;

  document.body.appendChild(link);

  link.click();

  link.remove();

  URL.revokeObjectURL(url);

  showToast("Financial report downloaded successfully.");
}

/* =========================================
   Logout Button & Session Security
========================================= */

function initializeLogout() {
  const logoutBtn = getElement("logoutBtn");
  if (!logoutBtn) return;

  logoutBtn.addEventListener("click", async () => {
    try {
      if (window.FinSightApi && typeof window.FinSightApi.post === "function") {
        await window.FinSightApi.post("/api/auth/logout", {});
      } else {
        await fetch("/api/auth/logout", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
        });
      }
    } catch (_) {}

    localStorage.removeItem("finsight_user_name");
    localStorage.removeItem("finsight_user_email");
    localStorage.removeItem("finsight_user_id");
    sessionStorage.clear();
    sessionStorage.setItem("auth_success_banner", "You have been logged out successfully.");
    window.location.href = "/?logged_out=1";
  });
}

// Handle bfcache / Back button navigation
window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    window.location.reload();
  }
});

// Populate logged-in user profile in sidebar and topbar from MongoDB / cache
function loadCurrentUserProfile() {
  const cachedName = localStorage.getItem("finsight_user_name");
  const cachedEmail = localStorage.getItem("finsight_user_email");
  if (cachedName) {
    document.querySelectorAll("[data-user-name]").forEach((el) => {
      el.textContent = cachedName;
    });
    document.querySelectorAll("[data-user-initial]").forEach((el) => {
      el.textContent = cachedName[0].toUpperCase();
    });
    if (cachedEmail) {
      document.querySelectorAll("[data-user-email]").forEach((el) => {
        el.textContent = cachedEmail;
      });
      document.querySelectorAll(".account-sub").forEach((el) => {
        el.textContent = cachedEmail;
      });
    }
    updateGreeting();
  }

  if (window.FinSightApi && typeof window.FinSightApi.get === "function") {
    window.FinSightApi.get("/api/auth/me")
      .then((res) => {
        const userObj = res?.user || (res?.success && res?.data) || res;
        if (userObj && (userObj.username || userObj.email)) {
          const username = userObj.username || userObj.email;
          localStorage.setItem("finsight_user_name", username);
          if (userObj.email) {
            localStorage.setItem("finsight_user_email", userObj.email);
          }
          if (userObj.id || userObj._id) {
            localStorage.setItem("finsight_user_id", String(userObj.id || userObj._id));
          }
          document.querySelectorAll("[data-user-name]").forEach((el) => {
            el.textContent = username;
          });
          document.querySelectorAll("[data-user-initial]").forEach((el) => {
            el.textContent = username[0].toUpperCase();
          });
          document.querySelectorAll("[data-user-email]").forEach((el) => {
            el.textContent = userObj.email || username;
          });
          document.querySelectorAll(".account-sub").forEach((el) => {
            el.textContent = userObj.email || "Personal account";
          });
          updateGreeting();
        }
      })
      .catch(() => {});
  }
}

/* =========================================
   Application Initialization
========================================= */

document.addEventListener("DOMContentLoaded", () => {
  setText("year", new Date().getFullYear());

  updateGreeting();

  if (window.lucide) {
    window.lucide.createIcons();
  }

  initializeMonthPicker();
  initializeNavigation();
  initializeMobileMenu();
  initializeNotifications();
  initializeProfileButton();
  initializeChartControls();
<<<<<<< HEAD
=======
  let chartResizeTimer = null;
  const onChartViewportChange = () => {
    window.clearTimeout(chartResizeTimer);
    chartResizeTimer = window.setTimeout(syncDashboardChartsViewport, 120);
  };
  window.addEventListener("resize", onChartViewportChange);
  window.addEventListener("orientationchange", onChartViewportChange);
>>>>>>> dev
  initializeLogout();
  loadCurrentUserProfile();

  void loadDashboard(selectedMonth);
});
