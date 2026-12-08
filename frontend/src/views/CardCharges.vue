<template>
  <div class="page-fill">
    <div class="page-head">
      <el-space wrap>
        <el-button :disabled="!cards.length" @click="openManual">
          <el-icon style="margin-right: 4px"><Plus /></el-icon>
          补录一笔
        </el-button>
        <el-button @click="exportExcel">
          <el-icon style="margin-right: 4px"><Document /></el-icon>
          导出 Excel
        </el-button>
      </el-space>
    </div>

    <div class="cards">
      <div class="stat">
        <div class="label"><span>区间已扣</span><el-icon style="color: #34d399"><Money /></el-icon></div>
        <div class="value" style="color: #34d399">{{ sums.paid }}</div>
      </div>
      <div class="stat">
        <div class="label"><span>已扣笔数</span><el-icon style="color: #60a5fa"><Tickets /></el-icon></div>
        <div class="value" style="color: #60a5fa">{{ sums.paidCount }}</div>
      </div>
      <div class="stat">
        <div class="label"><span>待确认</span><el-icon style="color: #f59e0b"><QuestionFilled /></el-icon></div>
        <div class="value" :class="sums.awaiting ? 'warn' : 'ok'">{{ sums.awaiting }}</div>
      </div>
      <div class="stat">
        <div class="label"><span>未扣费</span><el-icon style="color: #f87171"><CircleClose /></el-icon></div>
        <div class="value" :class="sums.unpaid ? 'danger' : 'ok'">{{ sums.unpaid }}</div>
      </div>
    </div>

    <div class="panel">
      <el-space wrap :size="12">
        <el-date-picker
          v-model="range"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="开始"
          end-placeholder="结束"
          style="width: 260px"
          @change="load"
        />
        <CardPicker v-model="query.card_id" :cards="cards" clearable placeholder="所属卡" width="240px" @update:model-value="load" />
        <el-select v-model="query.status" placeholder="状态" clearable style="width: 130px" @change="load">
          <el-option label="待确认" value="awaiting" />
          <el-option label="待扣费" value="pending" />
          <el-option label="已扣费" value="paid" />
          <el-option label="未扣费" value="unpaid" />
          <el-option label="已跳过" value="skipped" />
        </el-select>
      </el-space>
    </div>

    <div class="panel fill-table">
      <TableFill :data="rows" size="small" scrollbar-always-on>
        <el-table-column prop="planned_date" label="计划扣费日" width="110" />
        <el-table-column label="实际扣费日" width="110">
          <template #default="{ row }">{{ row.charged_date || "—" }}</template>
        </el-table-column>
        <el-table-column prop="card_display_name" label="所属卡" min-width="180" show-overflow-tooltip />
        <el-table-column label="订阅" min-width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ row.subscription_name || "手工补录" }}</template>
        </el-table-column>
        <el-table-column label="金额" min-width="110" align="right">
          <template #default="{ row }">{{ row.currency }} {{ money(row.amount) }}</template>
        </el-table-column>
        <el-table-column label="折算" min-width="100" align="right">
          <template #default="{ row }">{{ money(row.amount_base) }}</template>
        </el-table-column>
        <el-table-column label="状态" min-width="148">
          <template #default="{ row }">
            <span class="status-line">
              <el-tag size="small" :type="tagType(row)" effect="light">{{ row.status_label }}</el-tag>
              <span v-if="row.overdue_days > 0" class="danger">逾期 {{ row.overdue_days }} 天</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="248" class-name="col-ops">
          <template #default="{ row }">
            <ChargeConfirmActions v-if="row.awaiting" :charge="row" @done="load" />
            <el-popconfirm v-else title="删除这条扣费记录？" @confirm="remove(row)">
              <template #reference>
                <el-button size="small" text type="danger">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </TableFill>
    </div>

    <el-dialog v-model="manual.visible" title="补录一笔扣费" width="480px">
      <el-form label-width="100px">
        <el-form-item label="所属卡">
          <CardPicker v-model="manual.card_id" :cards="cards" width="100%" />
        </el-form-item>
        <el-form-item label="订阅">
          <el-select v-model="manual.subscription_id" clearable placeholder="可留空（一次性扣费）" style="width: 100%">
            <el-option
              v-for="s in manualSubs"
              :key="s.id"
              :label="`${s.name} · ${s.currency} ${s.amount}`"
              :value="s.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="计划扣费日">
          <el-date-picker v-model="manual.planned_date" type="date" value-format="YYYY-MM-DD" style="width: 180px" />
        </el-form-item>
        <el-form-item label="金额">
          <el-input-number v-model="manual.amount" :min="0" :precision="2" :step="1" style="width: 180px" />
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="manual.status">
            <el-radio-button value="paid">已扣费</el-radio-button>
            <el-radio-button value="pending">待确认</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="manual.notes" placeholder="如 一次性年费" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="manual.visible = false">取消</el-button>
        <el-button type="primary" :loading="manual.saving" @click="saveManual">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage } from "element-plus";
import { api, download } from "../api";
import { usePageLoad } from "../usePageLoad";
import TableFill from "../components/TableFill.vue";
import CardPicker from "../components/CardPicker.vue";
import ChargeConfirmActions from "../components/ChargeConfirmActions.vue";
import { chargeStatusTag, money, monthEndISO, monthStartISO, todayISO } from "../labels";

const route = useRoute();
const cards = ref([]);
const subs = ref([]);
const items = ref([]);
const range = ref([monthStartISO(), monthEndISO()]);
const query = reactive({
  card_id: route.query.card_id ? Number(route.query.card_id) : null,
  status: null,
});

const manual = reactive({
  visible: false,
  saving: false,
  card_id: null,
  subscription_id: null,
  planned_date: todayISO(),
  amount: 0,
  status: "paid",
  notes: "",
});

const manualSubs = computed(() => subs.value.filter((s) => s.card_id === manual.card_id));

const rows = computed(() => {
  if (query.status === "awaiting") return items.value.filter((r) => r.awaiting);
  if (query.status === "pending") return items.value.filter((r) => r.status === "pending" && !r.awaiting);
  return items.value;
});

const sums = computed(() => {
  const paid = items.value.filter((r) => r.status === "paid");
  return {
    paid: paid.reduce((s, r) => s + Number(r.amount_base || 0), 0).toFixed(2),
    paidCount: paid.length,
    awaiting: items.value.filter((r) => r.awaiting).length,
    unpaid: items.value.filter((r) => r.status === "unpaid").length,
  };
});

function tagType(row) {
  return chargeStatusTag[row.awaiting ? "awaiting" : row.status] || "info";
}

watch(
  () => manual.subscription_id,
  (id) => {
    const sub = subs.value.find((s) => s.id === id);
    if (sub) manual.amount = Number(sub.amount);
  }
);

function openManual() {
  manual.card_id = query.card_id || cards.value[0]?.id || null;
  manual.subscription_id = null;
  manual.planned_date = todayISO();
  manual.amount = 0;
  manual.status = "paid";
  manual.notes = "";
  manual.visible = true;
}

async function saveManual() {
  if (!manual.card_id) return ElMessage.warning("请选择所属卡");
  if (Number(manual.amount) <= 0) return ElMessage.warning("金额必须大于 0");
  manual.saving = true;
  try {
    await api.createCardCharge({
      card_id: manual.card_id,
      subscription_id: manual.subscription_id || null,
      planned_date: manual.planned_date,
      amount: Number(manual.amount).toFixed(2),
      status: manual.status,
      charged_date: manual.status === "paid" ? manual.planned_date : null,
      notes: manual.notes || null,
    });
    ElMessage.success("已补录");
    manual.visible = false;
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    manual.saving = false;
  }
}

async function load() {
  const [from, to] = range.value || [];
  const statusParam = ["paid", "unpaid", "skipped"].includes(query.status) ? query.status : null;
  try {
    const [cardRows, subRows, charges] = await Promise.all([
      api.cards(),
      api.cardSubscriptions(),
      api.cardCharges({
        card_id: query.card_id,
        status: statusParam,
        date_from: from,
        date_to: to,
      }),
    ]);
    cards.value = cardRows;
    subs.value = subRows;
    items.value = charges;
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function remove(row) {
  try {
    await api.deleteCardCharge(row.id);
    ElMessage.success("已删除");
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function exportExcel() {
  const [from, to] = range.value || [];
  const params = new URLSearchParams();
  if (from) params.set("date_from", from);
  if (to) params.set("date_to", to);
  if (query.card_id) params.set("card_id", query.card_id);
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

usePageLoad(load);
</script>

<style scoped>
.status-line {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  white-space: nowrap;
}
.status-line .danger {
  font-size: 12px;
}
</style>
