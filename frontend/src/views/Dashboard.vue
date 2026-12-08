<template>
  <div>
    <div class="page-head">
      <div></div>
      <el-space wrap>
        <el-button @click="load">刷新</el-button>
        <el-button type="primary" @click="runAuto">执行自动续费</el-button>
      </el-space>
    </div>

    <section class="hero-banner">
      <svg class="hero-wave" viewBox="0 0 420 220" fill="none" aria-hidden="true">
        <path d="M20 170c40-50 80-90 140-90s90 60 150 60 90-70 120-90" stroke="#c4d7ff" stroke-width="18" opacity=".35" />
        <path d="M0 150c50-40 90-70 150-70s100 55 150 55 80-50 130-70" stroke="#b8c9ff" stroke-width="14" opacity=".45" />
        <path d="M40 190c40-35 90-60 140-60s95 40 150 40 70-35 100-50" stroke="#9eb6ff" stroke-width="10" opacity=".55" />
      </svg>
      <div class="hero-copy">
        <h3>资产总览</h3>
        <p>本机台账 · 支出、余额与续费集中对照</p>
      </div>
      <div class="hero-metrics">
        <div class="hero-metric" v-for="c in heroMetrics" :key="c.label">
          <div class="value">{{ c.value }}</div>
          <div class="label">{{ c.label }}</div>
        </div>
      </div>
    </section>

    <div class="dash-grid-3">
      <div class="panel">
        <div class="chart-head"><h3>按平台分布</h3></div>
        <div class="donut-wrap">
          <div ref="p1" class="chart" style="height: 210px"></div>
          <div class="legend-list">
            <div v-for="(x, i) in data.by_provider || []" :key="x.name">
              <span class="dot" :style="{ background: palette[i % palette.length], display: 'inline-block', marginRight: '6px' }"></span>
              <b>{{ x.name }}</b>
              {{ Number(x.value).toFixed(0) }}
            </div>
          </div>
        </div>
      </div>
      <div class="panel">
        <div class="chart-head"><h3>按账户支出</h3></div>
        <div ref="p2" class="chart" style="height: 210px"></div>
      </div>
      <div class="panel">
        <div class="chart-head"><h3>近 12 月 / 预测</h3></div>
        <div ref="lineRef" class="chart" style="height: 210px"></div>
      </div>
    </div>

    <div class="dash-grid-2">
      <div class="panel">
        <div class="chart-head">
          <h3>即将到期</h3>
          <el-button link type="primary" @click="$router.push('/calendar')">查看日历</el-button>
        </div>
        <el-table :data="data.upcoming || []" size="small" max-height="320">
          <el-table-column prop="nickname" label="资产" min-width="120" />
          <el-table-column label="平台 / 账户" min-width="160">
            <template #default="{ row }">{{ row.provider_name }} / {{ row.account_name }}</template>
          </el-table-column>
          <el-table-column prop="next_renewal" label="到期日" width="110" />
          <el-table-column label="金额" width="120">
            <template #default="{ row }">{{ row.currency }} {{ row.price }} / {{ row.billing_cycle_label }}</template>
          </el-table-column>
          <el-table-column label="剩余" width="80">
            <template #default="{ row }">
              <span :class="dayClass(row.days_left)">{{ row.days_left }} 天</span>
            </template>
          </el-table-column>
          <el-table-column width="80">
            <template #default="{ row }">
              <el-button type="primary" link @click="renew.open(row)">续费</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div class="panel">
        <div class="chart-head">
          <h3>平台账户余额</h3>
          <el-button link type="primary" @click="$router.push('/accounts')">全部账户</el-button>
        </div>
        <div v-if="data.balances?.length">
          <div class="balance-row" v-for="(row, i) in data.balances" :key="row.name + row.provider_name">
            <span class="dot" :style="{ background: palette[i % palette.length] }"></span>
            <div>
              <b>{{ row.provider_name }} / {{ row.name }}</b>
              <div class="muted">预警 {{ row.low_balance_threshold }}</div>
            </div>
            <strong>{{ row.currency }} {{ row.balance }}</strong>
          </div>
        </div>
        <p v-else class="muted">暂无账户余额</p>
        <div class="cards" style="margin: 16px 0 0">
          <div class="stat" v-for="c in extraCards" :key="c.label">
            <div class="label">{{ c.label }}</div>
            <div class="value">{{ c.value }}</div>
          </div>
        </div>
      </div>
    </div>

    <div class="panel" v-if="data.alerts?.length">
      <h3>余额预警</h3>
      <el-alert
        v-for="(a, i) in data.alerts"
        :key="i"
        :title="a.message"
        type="warning"
        show-icon
        :closable="false"
        style="margin-bottom: 8px"
      />
    </div>

    <div class="panel" v-if="cardSummary.cardCount" :class="cardAttention ? 'card-attention' : ''">
      <h3>信用卡扣费</h3>
      <div class="card-summary">
        <div>
          <div class="k">待确认扣费</div>
          <div class="v" :class="cardSummary.pending ? 'warn' : 'ok'">{{ cardSummary.pending }} 笔</div>
        </div>
        <div>
          <div class="k">未来应扣</div>
          <div class="v">{{ cardSummary.dueTotal }}</div>
        </div>
        <div>
          <div class="k">余额不足</div>
          <div class="v" :class="cardSummary.shortCount ? 'danger' : 'ok'">
            {{ cardSummary.shortCount }}
          </div>
        </div>
        <div style="align-self: center; margin-left: auto">
          <el-button size="small" type="primary" plain @click="$router.push('/cards')">去处理</el-button>
        </div>
      </div>
      <div v-for="row in cardShortList" :key="row.key" class="card-short-row">
        <span class="name">{{ row.name }}</span>
        <span class="muted">未来 {{ row.days }} 天应扣 {{ row.currency }} {{ row.due }}</span>
        <span class="danger">缺口 {{ row.currency }} {{ row.gap }}</span>
      </div>
    </div>

    <RenewDialog ref="renew" @done="load" />
  </div>
</template>

<script setup>
import { computed, nextTick, onUnmounted, ref } from "vue";
import * as echarts from "echarts";
import { ElMessage } from "element-plus";
import { api } from "../api";
import { usePageLoad } from "../usePageLoad";
import RenewDialog from "../components/RenewDialog.vue";

const data = ref({ cards: {}, upcoming: [], alerts: [], actual_12m: [], forecast_12m: [] });
const cardsUpcoming = ref({ cards: [], short_count: 0, card_count: 0 });
const pendingCharges = ref([]);
const renew = ref();
const lineRef = ref();
const p1 = ref();
const p2 = ref();
const charts = [];
const palette = ["#6d5efc", "#5ad3e8", "#a78bfa", "#60a5fa", "#f59e0b", "#34d399"];

const cardSummary = computed(() => {
  const rows = cardsUpcoming.value.cards || [];
  const total = rows.reduce((sum, r) => sum + Number(r.due_total || 0), 0);
  return {
    cardCount: cardsUpcoming.value.card_count || 0,
    shortCount: cardsUpcoming.value.short_count || 0,
    pending: pendingCharges.value.length,
    dueTotal: total.toFixed(2),
  };
});

const cardShortList = computed(() => {
  const seen = new Set();
  const list = [];
  for (const row of cardsUpcoming.value.cards || []) {
    if (row.balance_state !== "short") continue;
    if (row.balance_mode === "account") {
      const key = `account:${row.card_account_id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      list.push({
        key,
        name: `${row.card_account_name || "持卡账户"} · 账户余额`,
        days: row.account_due_days || row.days,
        currency: row.balance_currency || row.currency,
        due: row.account_due_total,
        gap: row.gap,
      });
      continue;
    }
    list.push({
      key: `card:${row.card_id}`,
      name: row.display_name,
      days: row.days,
      currency: row.currency,
      due: row.due_total,
      gap: row.gap,
    });
  }
  return list;
});

const cardAttention = computed(
  () => cardSummary.value.pending > 0 || cardSummary.value.shortCount > 0
);

const heroMetrics = computed(() => {
  const c = data.value.cards || {};
  const cur = data.value.base_currency || "";
  const bal = (data.value.balance_by_currency || [])[0];
  return [
    { label: "在役资产", value: c.asset_count ?? "-" },
    { label: "月均支出", value: `${cur} ${c.monthly ?? "-"}` },
    { label: "年化支出", value: `${cur} ${c.annual ?? "-"}` },
    { label: "本月已付", value: `${cur} ${c.paid_this_month ?? "-"}` },
    { label: bal ? `${bal.currency} 余额` : "平台余额", value: bal?.amount ?? c.account_count ?? "-" },
  ];
});

const extraCards = computed(() => {
  const c = data.value.cards || {};
  return [
    { label: "本月待付", value: `${data.value.base_currency || ""} ${c.pending_this_month ?? "-"}` },
    { label: "即将到期", value: c.upcoming_count ?? "-" },
    { label: "余额预警", value: c.alert_count ?? "-" },
  ];
});

function dayClass(n) {
  if (n < 0 || n <= 3) return "danger";
  if (n <= 7) return "warn";
  return "ok";
}

const axis = {
  axisLine: { lineStyle: { color: "#e4e7ef" } },
  axisLabel: { color: "#8b93a7" },
  splitLine: { lineStyle: { color: "#f1f3f8" } },
};

const tip = {
  backgroundColor: "#fff",
  borderColor: "#e4e7ef",
  textStyle: { color: "#1d2433" },
};

function pie(el, list) {
  const ch = echarts.init(el);
  charts.push(ch);
  ch.setOption({
    color: palette,
    tooltip: { trigger: "item", ...tip },
    series: [
      {
        type: "pie",
        radius: ["58%", "78%"],
        center: ["50%", "50%"],
        avoidLabelOverlap: true,
        label: { show: false },
        itemStyle: { borderColor: "#fff", borderWidth: 3 },
        data: (list || []).map((x) => ({ name: x.name, value: Number(x.value) })),
      },
    ],
  });
}

function bars(el, list) {
  const ch = echarts.init(el);
  charts.push(ch);
  ch.setOption({
    tooltip: { trigger: "axis", ...tip },
    grid: { left: 8, right: 8, top: 16, bottom: 8, containLabel: true },
    xAxis: { type: "category", data: (list || []).map((x) => x.name), ...axis },
    yAxis: { type: "value", ...axis },
    series: [
      {
        type: "bar",
        barWidth: 14,
        itemStyle: { color: "#6d5efc", borderRadius: [6, 6, 0, 0] },
        data: (list || []).map((x) => Number(x.value)),
      },
    ],
  });
}

function render() {
  charts.splice(0).forEach((c) => c.dispose());
  if (lineRef.value) {
    const ch = echarts.init(lineRef.value);
    charts.push(ch);
    const allMonths = Array.from(
      new Set([
        ...(data.value.actual_12m || []).map((x) => x.month),
        ...(data.value.forecast_12m || []).map((x) => x.month),
      ])
    ).sort();
    ch.setOption({
      tooltip: { trigger: "axis", ...tip },
      grid: { left: 8, right: 8, top: 24, bottom: 8, containLabel: true },
      xAxis: { type: "category", data: allMonths, ...axis },
      yAxis: { type: "value", ...axis },
      series: [
        {
          name: "实际支出",
          type: "bar",
          barWidth: 10,
          itemStyle: { color: "#c4b5fd", borderRadius: [4, 4, 0, 0] },
          data: (data.value.actual_12m || []).map((x) => [x.month, Number(x.amount)]),
        },
        {
          name: "预测",
          type: "line",
          smooth: true,
          symbol: "none",
          lineStyle: { width: 3, color: "#6d5efc" },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: "rgba(109, 94, 252, 0.22)" },
              { offset: 1, color: "rgba(109, 94, 252, 0)" },
            ]),
          },
          data: (data.value.forecast_12m || []).map((x) => [x.month, Number(x.amount)]),
        },
      ],
    });
  }
  if (p1.value) pie(p1.value, data.value.by_provider);
  if (p2.value) bars(p2.value, data.value.by_account);
}

async function load() {
  data.value = await api.dashboard();
  try {
    const [upcoming, pending] = await Promise.all([
      api.cardsUpcoming(),
      api.pendingCardCharges(),
    ]);
    cardsUpcoming.value = upcoming;
    pendingCharges.value = pending;
  } catch {
    /* 信用卡模块读取失败不影响仪表盘主体 */
  }
  await nextTick();
  render();
}

async function runAuto() {
  const r = await api.autoRun();
  ElMessage.success(`自动续费完成 ${r.results?.length || 0} 条处理`);
  const notices = (r.results || []).map((item) => item.notice_message).filter(Boolean);
  if (notices.length) ElMessage.warning(notices.slice(0, 3).join("；"));
  load();
}

usePageLoad(async () => {
  await load();
  requestAnimationFrame(() => charts.forEach((c) => c.resize()));
});
onUnmounted(() => charts.splice(0).forEach((c) => c.dispose()));
</script>

<style scoped>
.card-attention {
  border-color: #fcd34d;
}
.card-summary {
  display: flex;
  gap: 28px;
  flex-wrap: wrap;
}
.card-summary .k {
  font-size: 12px;
  color: var(--text-sub);
}
.card-summary .v {
  margin-top: 4px;
  font-size: 18px;
  font-weight: 700;
}
.card-short-row {
  display: flex;
  gap: 16px;
  align-items: center;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
  font-size: 13px;
}
.card-short-row .name {
  min-width: 200px;
  font-weight: 600;
}
</style>
