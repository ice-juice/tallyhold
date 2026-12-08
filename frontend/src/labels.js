export const billingCycleLabel = {
  weekly: "周缴",
  monthly: "月缴",
  quarterly: "季缴",
  yearly: "年缴",
};

export const billingCycleOptions = [
  { value: "weekly", label: "周缴" },
  { value: "monthly", label: "月缴" },
  { value: "quarterly", label: "季缴" },
  { value: "yearly", label: "年缴" },
];

export function cycleName(cycle) {
  return billingCycleLabel[cycle] || cycle || "月缴";
}

function lastDay(year, month) {
  return new Date(year, month, 0).getDate();
}

export function addMonthsISO(iso, months) {
  const [y, m, d] = iso.split("-").map(Number);
  const isEnd = d === lastDay(y, m);
  const total = m - 1 + months;
  const ny = y + Math.floor(total / 12);
  const nm = ((total % 12) + 12) % 12 + 1;
  const last = lastDay(ny, nm);
  const day = isEnd || d > last ? last : d;
  return `${ny}-${String(nm).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

export function addBillingCyclesISO(iso, cycle, n = 1) {
  if (!iso) return "";
  if (cycle === "weekly") {
    const dt = new Date(`${iso}T00:00:00`);
    dt.setDate(dt.getDate() + 7 * n);
    return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
  }
  const months = { monthly: 1, quarterly: 3, yearly: 12 }[cycle] || 1;
  return addMonthsISO(iso, months * n);
}

export const kindLabel = {
  recharge: "余额充值",
  new_order: "购买新增",
  renewal: "续费",
  other: "其他",
};

export const billCategoryLabel = {
  renewal: "续费",
  new_order: "新购",
  surcharge: "附加费",
  plan_change: "升级/降级",
  traffic_pack: "流量包",
  other: "其他",
};

export const assetTypeLabel = {
  dedicated: "独立服务器",
  vps: "VPS",
  other: "其他",
};

export const assetStatusLabel = {
  active: "在役",
  expired: "过期",
  archived: "已归档",
};

export const txnTypeLabel = {
  recharge: "充值",
  adjust: "调整",
  renewal_debit: "续费扣款",
  purchase_debit: "购买扣款",
};

export const channelLabel = {
  alipay: "支付宝",
  wechat: "微信",
  bank: "银行转账",
  card: "银行卡/信用卡",
  paypal: "PayPal",
  usdt: "USDT",
  other: "其他",
};

export const notifyKindLabel = {
  upcoming: "到期续费",
  renewed: "已续费",
  plan_change: "升级/降级",
  traffic_pack: "流量包",
  threshold: "余额阈值",
  gap: "余额缺口",
  renewal_failed: "自动续费失败",
  test: "测试发送",
};

export const notifyChannelLabel = {
  telegram: "Telegram",
  email: "邮件",
  bark: "Bark",
};

export const cardBrandLabel = {
  visa: "Visa",
  mastercard: "Mastercard",
  unionpay: "银联",
  amex: "American Express",
  jcb: "JCB",
  discover: "Discover",
  other: "其他",
};

export const cardBrandOptions = Object.entries(cardBrandLabel).map(([value, label]) => ({
  value,
  label,
}));

export const cardStatusLabel = {
  active: "在用",
  archived: "已归档",
};

export const cardSubStatusLabel = {
  active: "在用",
  paused: "已暂停",
  cancelled: "已取消",
};

export const cardSubStatusTag = {
  active: "success",
  paused: "warning",
  cancelled: "info",
};

export const chargeStatusLabel = {
  pending: "待扣费",
  awaiting: "待确认",
  paid: "已扣费",
  unpaid: "未扣费",
  skipped: "已跳过",
};

export const chargeStatusTag = {
  pending: "info",
  awaiting: "warning",
  paid: "success",
  unpaid: "danger",
  skipped: "info",
};

export const balanceStateLabel = {
  sufficient: "余额充足",
  short: "余额不足",
  unknown: "余额未维护",
};

export const granularityOptions = [
  { value: "week", label: "按周" },
  { value: "month", label: "按月" },
  { value: "year", label: "按年" },
];

export const confirmResultLabel = {
  paid: "已扣费",
  unpaid: "未扣费",
  skipped: "已跳过",
};

export function todayISO() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function monthStartISO(offsetMonths = 0) {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() + offsetMonths);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`;
}

export function monthEndISO(offsetMonths = 0) {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() + offsetMonths + 1);
  d.setDate(0);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** 金额统一两位小数展示。后端返回的 Decimal 经 JSON 会变成 20 这样的整数。 */
export function money(value) {
  const n = Number(value);
  return Number.isFinite(n) ? n.toFixed(2) : "0.00";
}
