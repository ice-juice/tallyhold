<template>
  <div class="page-fill">
    <div class="page-head">
      <el-space wrap>
        <el-button type="primary" :disabled="!cards.length" @click="subDialog.open(null, query.card_id)">
          <el-icon style="margin-right: 4px"><Plus /></el-icon>
          新增订阅
        </el-button>
      </el-space>
    </div>

    <div class="panel">
      <el-space wrap :size="12">
        <el-input
          v-model="query.q"
          placeholder="搜索订阅名 / 商户 / 备注"
          clearable
          style="width: 240px"
          @change="load"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <CardPicker v-model="query.card_id" :cards="cards" clearable placeholder="所属卡" width="240px" @update:model-value="load" />
        <el-select v-model="query.cycle" placeholder="扣费周期" clearable style="width: 130px">
          <el-option v-for="c in billingCycleOptions" :key="c.value" :label="c.label" :value="c.value" />
        </el-select>
        <el-select v-model="query.status" placeholder="状态" clearable style="width: 130px" @change="load">
          <el-option label="在用" value="active" />
          <el-option label="已暂停" value="paused" />
          <el-option label="已取消" value="cancelled" />
        </el-select>
      </el-space>
    </div>

    <div class="panel fill-table">
      <TableFill :data="rows" size="small" scrollbar-always-on>
        <el-table-column prop="name" label="订阅名" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <span style="font-weight: 600">{{ row.name }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="card_display_name" label="所属卡" min-width="180" show-overflow-tooltip />
        <el-table-column prop="merchant" label="商户" min-width="130" show-overflow-tooltip>
          <template #default="{ row }">{{ row.merchant || "—" }}</template>
        </el-table-column>
        <el-table-column label="金额" min-width="110" align="right">
          <template #default="{ row }">{{ row.currency }} {{ money(row.amount) }}</template>
        </el-table-column>
        <el-table-column prop="billing_cycle_label" label="周期" width="80" />
        <el-table-column label="下次扣费" min-width="188">
          <template #default="{ row }">
            <span v-if="row.status === 'cancelled'" class="due-line muted">已取消 {{ row.cancelled_at }}</span>
            <span v-else class="due-line">
              <span :class="dueClass(row)">{{ row.next_charge }}</span>
              <span class="muted">{{ dueText(row) }}</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="提前提醒" width="110">
          <template #default="{ row }">
            <template v-if="row.remind_days !== null">{{ row.remind_days }} 天</template>
            <span v-else class="muted">跟随 {{ row.effective_remind_days }} 天</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="cardSubStatusTag[row.status]" effect="light">
              {{ cardSubStatusLabel[row.status] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="280" class-name="col-ops">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button size="small" text @click="subDialog.open(row)">编辑</el-button>
              <el-button v-if="row.status === 'active'" size="small" text @click="pause(row)">暂停</el-button>
              <el-button v-else size="small" text @click="resume(row)">恢复</el-button>
              <el-button
                v-if="row.status !== 'cancelled'"
                size="small"
                text
                type="warning"
                @click="cancelDialog.open(row)"
              >
                取消订阅
              </el-button>
              <el-popconfirm
                :title="`删除 ${row.name}？待扣计划会删除，已确认的历史会保留。`"
                width="260"
                @confirm="remove(row)"
              >
                <template #reference>
                  <el-button size="small" text type="danger">删除</el-button>
                </template>
              </el-popconfirm>
            </div>
          </template>
        </el-table-column>
      </TableFill>
    </div>

    <SubscriptionDialog ref="subDialog" :cards="cards" @saved="load" />
    <CancelSubscriptionDialog ref="cancelDialog" @done="load" />
  </div>
</template>

<script setup>
import { computed, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import { ElMessage } from "element-plus";
import { api } from "../api";
import { usePageLoad } from "../usePageLoad";
import TableFill from "../components/TableFill.vue";
import CardPicker from "../components/CardPicker.vue";
import SubscriptionDialog from "../components/SubscriptionDialog.vue";
import CancelSubscriptionDialog from "../components/CancelSubscriptionDialog.vue";
import { billingCycleOptions, cardSubStatusLabel, cardSubStatusTag, money } from "../labels";

const route = useRoute();
const cards = ref([]);
const items = ref([]);
const subDialog = ref();
const cancelDialog = ref();

const query = reactive({
  q: "",
  card_id: route.query.card_id ? Number(route.query.card_id) : null,
  cycle: null,
  status: "active",
});

const rows = computed(() =>
  query.cycle ? items.value.filter((r) => r.billing_cycle === query.cycle) : items.value
);

function dueClass(row) {
  if (row.days_left === null || row.days_left === undefined) return "";
  if (row.days_left < 0) return "danger";
  if (row.days_left <= row.effective_remind_days) return "warn";
  return "";
}

function dueText(row) {
  const n = row.days_left;
  if (n === null || n === undefined) return "";
  if (n > 0) return `还有 ${n} 天`;
  if (n === 0) return "今天";
  return `已逾期 ${Math.abs(n)} 天`;
}

async function load() {
  try {
    const [cardRows, subs] = await Promise.all([
      api.cards(),
      api.cardSubscriptions({
        card_id: query.card_id,
        status: query.status,
        q: query.q.trim(),
      }),
    ]);
    cards.value = cardRows;
    items.value = subs;
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function pause(row) {
  try {
    await api.pauseCardSubscription(row.id);
    ElMessage.success("已暂停");
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function resume(row) {
  try {
    await api.resumeCardSubscription(row.id);
    ElMessage.success("已恢复");
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function remove(row) {
  try {
    const res = await api.deleteCardSubscription(row.id);
    ElMessage.success(`已删除，清除 ${res.removed} 条待扣计划，保留 ${res.detached} 条历史`);
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  }
}

usePageLoad(load);
</script>

<style scoped>
.due-line {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  max-width: 100%;
  white-space: nowrap;
}
.row-actions {
  display: inline-flex;
  align-items: center;
  flex-wrap: nowrap;
  white-space: nowrap;
}
</style>
