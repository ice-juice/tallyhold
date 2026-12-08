async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const isForm = options.body instanceof FormData;
  if (!isForm && options.body && typeof options.body !== "string") {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }
  const res = await fetch(path, { ...options, headers });
  if (res.status === 204) return null;
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const err = new Error(
      (data && (data.detail?.detail || data.detail || data.message)) || `请求失败 ${res.status}`
    );
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

function toQuery(params = {}) {
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") q.set(k, v);
  });
  return q.toString();
}

export const api = {
  health: () => request("/api/health"),
  dashboard: () => request("/api/dashboard"),
  alerts: () => request("/api/alerts"),
  calendar: (year, month) => request(`/api/calendar?year=${year}&month=${month}`),
  settings: () => request("/api/settings"),
  saveSettings: (body) => request("/api/settings", { method: "PUT", body }),
  autostart: () => request("/api/settings/autostart"),
  setAutostart: (enabled) =>
    request("/api/settings/autostart", { method: "PUT", body: { enabled } }),
  testNotify: (channel, extra = {}) =>
    request("/api/notify/test", { method: "POST", body: { channel, ...extra } }),
  resendRenewalNotice: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") q.set(k, v);
    });
    const s = q.toString();
    return request(s ? `/api/notify/renewals/resend?${s}` : "/api/notify/renewals/resend", { method: "POST" });
  },
  telegramChats: (body = {}) => request("/api/notify/telegram/chats", { method: "POST", body }),
  notifySecrets: () => request("/api/notify/secrets"),
  saveNotifySecrets: (body) => request("/api/notify/secrets", { method: "PUT", body }),
  notifyLogs: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") q.set(k, v);
    });
    const s = q.toString();
    return request(s ? `/api/notify/logs?${s}` : "/api/notify/logs");
  },
  notifyLog: (id) => request(`/api/notify/logs/${id}`),
  providers: () => request("/api/providers"),
  createProvider: (body) => request("/api/providers", { method: "POST", body }),
  updateProvider: (id, body) => request(`/api/providers/${id}`, { method: "PUT", body }),
  deleteProvider: (id) => request(`/api/providers/${id}`, { method: "DELETE" }),
  accounts: (providerId) =>
    request(providerId ? `/api/accounts?provider_id=${providerId}` : "/api/accounts"),
  createAccount: (body) => request("/api/accounts", { method: "POST", body }),
  updateAccount: (id, body) => request(`/api/accounts/${id}`, { method: "PUT", body }),
  deleteAccount: (id) => request(`/api/accounts/${id}`, { method: "DELETE" }),
  recharge: (id, body) => request(`/api/accounts/${id}/recharge`, { method: "POST", body }),
  adjust: (id, body) => request(`/api/accounts/${id}/adjust`, { method: "POST", body }),
  txns: (id) => request(`/api/accounts/${id}/txns`),
  assets: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") q.set(k, v);
    });
    const s = q.toString();
    return request(s ? `/api/assets?${s}` : "/api/assets");
  },
  createAsset: (body) => request("/api/assets", { method: "POST", body }),
  updateAsset: (id, body) => request(`/api/assets/${id}`, { method: "PUT", body }),
  deleteAsset: (id) => request(`/api/assets/${id}?confirm=true`, { method: "DELETE" }),
  renew: (id, body) => request(`/api/assets/${id}/renew`, { method: "POST", body }),
  transfer: (id, body) => request(`/api/assets/${id}/transfer`, { method: "POST", body }),
  archive: (id) => request(`/api/assets/${id}/archive`, { method: "POST" }),
  payAccounts: () => request("/api/pay-accounts"),
  createPayAccount: (body) => request("/api/pay-accounts", { method: "POST", body }),
  updatePayAccount: (id, body) => request(`/api/pay-accounts/${id}`, { method: "PUT", body }),
  deletePayAccount: (id) => request(`/api/pay-accounts/${id}`, { method: "DELETE" }),
  uploadPayAccountIcon: (id, file) => {
    const body = new FormData();
    body.append("file", file);
    return request(`/api/pay-accounts/${id}/icon`, { method: "POST", body });
  },
  deletePayAccountIcon: (id) => request(`/api/pay-accounts/${id}/icon`, { method: "DELETE" }),
  payments: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") q.set(k, v);
    });
    return request(`/api/payments?${q.toString()}`);
  },
  payment: (id) => request(`/api/payments/${id}`),
  createPayment: (body) => request("/api/payments", { method: "POST", body }),
  updatePayment: (id, body) => request(`/api/payments/${id}`, { method: "PUT", body }),
  deletePayment: (id) => request(`/api/payments/${id}`, { method: "DELETE" }),
  uploadPaymentFiles: (id, files) => {
    const body = new FormData();
    files.forEach((f) => body.append("files", f));
    return request(`/api/payments/${id}/files`, { method: "POST", body });
  },
  deletePaymentFile: (id, fileId) => request(`/api/payments/${id}/files/${fileId}`, { method: "DELETE" }),
  reportCash: (year, month) => request(`/api/reports/cash?year=${year}&month=${month}`),
  reportAccrual: (year, month) => request(`/api/reports/accrual?year=${year}&month=${month}`),
  reportReconcile: (year, month) => request(`/api/reports/reconcile?year=${year}&month=${month}`),
  bills: (year, month) => {
    const q = new URLSearchParams();
    if (year) q.set("year", year);
    if (month) q.set("month", month);
    return request(`/api/bills?${q.toString()}`);
  },
  createBill: (body) => request("/api/bills", { method: "POST", body }),
  deleteBill: (id) => request(`/api/bills/${id}`, { method: "DELETE" }),
  autoRun: () => request("/api/renewals/auto-run", { method: "POST" }),
  previewExcel: (file) => {
    const body = new FormData();
    body.append("file", file);
    return request("/api/excel/preview", { method: "POST", body });
  },
  importExcel: (file, mode) => {
    const body = new FormData();
    body.append("file", file);
    return request(`/api/excel/import?mode=${mode}`, { method: "POST", body });
  },
  cardAccounts: () => request("/api/card-accounts"),
  createCardAccount: (body) => request("/api/card-accounts", { method: "POST", body }),
  updateCardAccount: (id, body) => request(`/api/card-accounts/${id}`, { method: "PUT", body }),
  updateCardAccountBalance: (id, balance) =>
    request(`/api/card-accounts/${id}/balance`, { method: "PUT", body: { balance } }),
  deleteCardAccount: (id) => request(`/api/card-accounts/${id}`, { method: "DELETE" }),
  cards: (params = {}) => {
    const s = toQuery(params);
    return request(s ? `/api/cards?${s}` : "/api/cards");
  },
  card: (id) => request(`/api/cards/${id}`),
  createCard: (body) => request("/api/cards", { method: "POST", body }),
  updateCard: (id, body) => request(`/api/cards/${id}`, { method: "PUT", body }),
  deleteCard: (id) => request(`/api/cards/${id}?confirm=true`, { method: "DELETE" }),
  cardNumber: (id) => request(`/api/cards/${id}/number`),
  setCardNumber: (id, number) => request(`/api/cards/${id}/number`, { method: "POST", body: { number } }),
  clearCardNumber: (id) => request(`/api/cards/${id}/number`, { method: "DELETE" }),
  updateCardBalance: (id, balance) =>
    request(`/api/cards/${id}/balance`, { method: "PUT", body: { balance } }),
  cardsUpcoming: () => request("/api/cards/upcoming"),
  cardStats: (params = {}) => {
    const s = toQuery(params);
    return request(s ? `/api/cards/stats?${s}` : "/api/cards/stats");
  },
  scanCards: () => request("/api/cards/scan", { method: "POST" }),
  cardSubscriptions: (params = {}) => {
    const s = toQuery(params);
    return request(s ? `/api/card-subscriptions?${s}` : "/api/card-subscriptions");
  },
  createCardSubscription: (body) => request("/api/card-subscriptions", { method: "POST", body }),
  updateCardSubscription: (id, body) =>
    request(`/api/card-subscriptions/${id}`, { method: "PUT", body }),
  deleteCardSubscription: (id) => request(`/api/card-subscriptions/${id}`, { method: "DELETE" }),
  cancelCardSubscription: (id, body = {}) =>
    request(`/api/card-subscriptions/${id}/cancel`, { method: "POST", body }),
  resumeCardSubscription: (id) =>
    request(`/api/card-subscriptions/${id}/resume`, { method: "POST" }),
  pauseCardSubscription: (id) =>
    request(`/api/card-subscriptions/${id}/pause`, { method: "POST" }),
  cardCharges: (params = {}) => {
    const s = toQuery(params);
    return request(s ? `/api/card-charges?${s}` : "/api/card-charges");
  },
  pendingCardCharges: (cardId) => {
    const s = toQuery({ card_id: cardId });
    return request(s ? `/api/card-charges/pending?${s}` : "/api/card-charges/pending");
  },
  createCardCharge: (body) => request("/api/card-charges", { method: "POST", body }),
  confirmCardCharge: (id, body) =>
    request(`/api/card-charges/${id}/confirm`, { method: "POST", body }),
  confirmCardChargesBatch: (body) =>
    request("/api/card-charges/confirm-batch", { method: "POST", body }),
  deleteCardCharge: (id) => request(`/api/card-charges/${id}`, { method: "DELETE" }),
};

function exportErrorMessage(res, text) {
  let detail = `导出失败（${res.status}）`;
  try {
    const data = text ? JSON.parse(text) : null;
    const raw = data && (data.detail?.detail || data.detail || data.message);
    if (typeof raw === "string" && raw.trim()) return raw;
  } catch {
    /* 响应不是 JSON */
  }
  return detail;
}

export async function download(url, filename) {
  let res;
  try {
    res = await fetch(url);
  } catch {
    throw new Error("导出失败，无法连接服务器");
  }
  if (!res.ok) {
    const text = await res.text();
    throw new Error(exportErrorMessage(res, text));
  }
  const type = (res.headers.get("content-type") || "").toLowerCase();
  if (!type.includes("spreadsheet") && !type.includes("octet-stream")) {
    throw new Error("服务器没有返回 Excel 文件");
  }
  const blob = await res.blob();
  if (!blob.size) throw new Error("导出文件为空");
  const objectUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objectUrl;
  a.download = filename || "export.xlsx";
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
}
