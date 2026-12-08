<template>
  <div class="page-fill">
    <div class="page-head">
      <el-space wrap>
        <el-button @click="exportExcel">
          <el-icon style="margin-right: 4px"><Document /></el-icon>
          导出 Excel
        </el-button>
      </el-space>
    </div>

    <div class="panel">
      <el-space wrap :size="12">
        <el-radio-group v-model="granularity" @change="onGranularity">
          <el-radio-button v-for="g in granularityOptions" :key="g.value" :value="g.value">
            {{ g.label }}
          </el-radio-button>
        </el-radio-group>
        <el-date-picker
          v-model="range"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="开始"
          end-placeholder="结束"
          style="width: 260px"
          @change="load"
        />
        <CardPicker v-model="cardId" :cards="cards" clearable placeholder="全部卡" width="240px" @update:model-value="load" />
        <el-checkbox-group v-model="basisPick" @change="load">
          <el-checkbox value="actual">已发生</el-checkbox>
          <el-checkbox value="planned">未来计划</el-checkbox>
        </el-checkbox-group>
      </el-space>
    </div>

    <div class="cards">
      <div class="stat">
        <div class="label"><span>区间合计（{{ report.base_currency }}）</span><el-icon style="color: #60a5fa"><Money /></el-icon></div>
        <div class="value" style="color: #60a5fa">{{ money(report.totals?.total_base) }}</div>
      </div>
      <div class="stat">
        <div class="label"><span>平均每期</span><el-icon style="color: #818cf8"><DataLine /></el-icon></div>
        <div class="value" style="color: #818cf8">{{ money(report.average_base) }}</div>
      </div>
      <div class="stat">
        <div class="label"><span>最高一期</span><el-icon style="color: #f59e0b"><TrendCharts /></el-icon></div>
        <div class="value" style="color: #f59e0b">{{ money(report.peak?.total_base) }}</div>
        <div class="muted" style="font-size: 12px; margin-top: 2px">{{ report.peak?.label || "—" }}</div>
      </div>
      <div class="stat">
        <div class="label"><span>覆盖卡数</span><el-icon style="color: #34d399"><CreditCard /></el-icon></div>
        <div class="value" style="color: #34d399">{{ report.card_count ?? 0 }}</div>
      </div>
    </div>

    <div class="panel">
      <h3>每期扣费（按卡堆叠）</h3>
      <div ref="barRef" class="chart"></div>
    </div>

    <div class="two-col">
      <div class="panel">
        <h3>按卡占比</h3>
        <div ref="pieRef" class="chart" style="height: 240px"></div>
      </div>
      <div class="panel">
        <h3>订阅排行（前 10）</h3>
        <div ref="rankRef" class="chart" style="height: 240px"></div>
      </div>
    </div>

    <div class="panel">
      <h3>汇总表</h3>
      <el-table :data="tableRows" size="small" border scrollbar-always-on>
        <el-table-column prop="name" label="信用卡" min-width="190" fixed show-overflow-tooltip>
          <template #default="{ row }">
            <span :style="{ fontWeight: row.isTotal ? 700 : 500 }">{{ row.name }}</span>
          </template>
        </el-table-column>
        <el-table-column
          v-for="bucket in report.buckets || []"
          :key="bucket.key"
          :label="bucket.label"
          min-width="110"
          align="right"
        >
          <template #default="{ row }">
            <span :style="{ fontWeight: row.isTotal ? 700 : 400 }">{{ row.cells[bucket.key] === "" ? "—" : money(row.cells[bucket.key]) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="合计" min-width="110" align="right" fixed="right">
          <template #default="{ row }">
            <span style="font-weight: 700">{{ money(row.total) }}</span>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onUnmounted, ref } from "vue";
import * as echarts from "echarts";
import { ElMessage } from "element-plus";
import { api, download } from "../api";
import { usePageLoad } from "../usePageLoad";
import CardPicker from "../components/CardPicker.vue";
import { granularityOptions, money, monthStartISO, monthEndISO } from "../labels";

const cards = ref([]);
const report = ref({ buckets: [], totals: {}, by_card: [], by_subscription: [], base_currency: "USD" });
const granularity = ref("month");
const range = ref([monthStartISO(-8), monthEndISO(3)]);
const cardId = ref(null);
const basisPick = ref(["actual", "planned"]);

const barRef = ref();
const pieRef = ref();
const rankRef = ref();
const charts = [];

const basis = computed(() => {
  const hasActual = basisPick.value.includes("actual");
  const hasPlanned = basisPick.value.includes("planned");
  if (hasActual && hasPlanned) return "both";
  if (hasPlanned) return "planned";
  return "actual";
});

const tableRows = computed(() => {
  const buckets = report.value.buckets || [];
  const rows = (report.value.by_card || []).map((card) => {
    const cells = {};
    buckets.forEach((bucket) => {
      const hit = bucket.per_card.find((r) => r.card_id === card.card_id);
      cells[bucket.key] = hit ? hit.total_base : "";
    });
    return { name: card.display_name, cells, total: card.total_base, isTotal: false };
  });
  const totalCells = {};
  buckets.forEach((bucket) => {
    totalCells[bucket.key] = bucket.total_base;
  });
  rows.push({
    name: "全部卡合计",
    cells: totalCells,
    total: report.value.totals?.total_base ?? "0.00",
    isTotal: true,
  });
  return rows;
});

function onGranularity(value) {
  const year = new Date().getFullYear();
  if (value === "week") range.value = [isoShiftDays(-7 * 8), isoShiftDays(7 * 3 + 6)];
  else if (value === "year") range.value = [`${year - 3}-01-01`, `${year + 1}-12-31`];
  else range.value = [monthStartISO(-8), monthEndISO(3)];
  load();
}

function isoShiftDays(days) {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function disposeCharts() {
  charts.splice(0).forEach((c) => c.dispose());
}

function renderBar() {
  if (!barRef.value) return;
  const chart = echarts.init(barRef.value);
  charts.push(chart);
  const buckets = report.value.buckets || [];
  const cardRows = report.value.by_card || [];
  const series = [];
  cardRows.forEach((card) => {
    if (basis.value !== "planned") {
      series.push({
        name: `${card.display_name} · 已发生`,
        type: "bar",
        stack: "actual",
        emphasis: { focus: "series" },
        data: buckets.map((b) => {
          const hit = b.per_card.find((r) => r.card_id === card.card_id);
          return hit ? Number(hit.actual_base) : 0;
        }),
      });
    }
    if (basis.value !== "actual") {
      series.push({
        name: `${card.display_name} · 未来`,
        type: "bar",
        stack: "planned",
        itemStyle: { opacity: 0.55 },
        emphasis: { focus: "series" },
        data: buckets.map((b) => {
          const hit = b.per_card.find((r) => r.card_id === card.card_id);
          return hit ? Number(hit.planned_base) : 0;
        }),
      });
    }
  });
  chart.setOption({
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    legend: { type: "scroll", bottom: 0, textStyle: { fontSize: 11 } },
    grid: { left: 50, right: 16, top: 20, bottom: 56 },
    xAxis: { type: "category", data: buckets.map((b) => b.label), axisLabel: { fontSize: 11, rotate: buckets.length > 8 ? 30 : 0 } },
    yAxis: { type: "value", axisLabel: { fontSize: 11 } },
    series,
  });
}

function renderPie() {
  if (!pieRef.value) return;
  const chart = echarts.init(pieRef.value);
  charts.push(chart);
  chart.setOption({
    tooltip: { trigger: "item" },
    series: [
      {
        type: "pie",
        radius: ["45%", "70%"],
        itemStyle: { borderRadius: 6, borderColor: "#fff", borderWidth: 2 },
        label: { fontSize: 11 },
        data: (report.value.by_card || []).map((c) => ({
          name: c.display_name,
          value: Number(c.total_base),
        })),
      },
    ],
  });
}

function renderRank() {
  if (!rankRef.value) return;
  const chart = echarts.init(rankRef.value);
  charts.push(chart);
  const rows = (report.value.by_subscription || []).slice(0, 10).reverse();
  chart.setOption({
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    grid: { left: 110, right: 24, top: 10, bottom: 24 },
    xAxis: { type: "value", axisLabel: { fontSize: 11 } },
    yAxis: { type: "category", data: rows.map((r) => r.name), axisLabel: { fontSize: 11 } },
    series: [
      {
        type: "bar",
        barWidth: 12,
        itemStyle: { color: "#6d5efc", borderRadius: [0, 6, 6, 0] },
        data: rows.map((r) => Number(r.total_base)),
      },
    ],
  });
}

async function load() {
  const [start, end] = range.value || [];
  try {
    const [cardRows, data] = await Promise.all([
      api.cards(),
      api.cardStats({
        granularity: granularity.value,
        start,
        end,
        card_id: cardId.value,
        basis: basis.value,
      }),
    ]);
    cards.value = cardRows;
    report.value = data;
    await nextTick();
    disposeCharts();
    renderBar();
    renderPie();
    renderRank();
    requestAnimationFrame(() => charts.forEach((c) => c.resize()));
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function exportExcel() {
  const [start, end] = range.value || [];
  const params = new URLSearchParams();
  if (start) params.set("date_from", start);
  if (end) params.set("date_to", end);
  if (cardId.value) params.set("card_id", cardId.value);
  const s = params.toString();
  try {
    await download(
      s ? `/api/excel/export/card-charges?${s}` : "/api/excel/export/card-charges",
      "card-charges.xlsx"
    );
  } catch (e) {
    ElMessage.error(e.message);
  }
}

onUnmounted(disposeCharts);
usePageLoad(load);
</script>

<style scoped>
.page-fill {
  overflow-y: auto;
}
</style>
