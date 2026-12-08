<template>
  <div class="page-fill">
    <div class="page-head">
      <input
        v-model="keyword"
        class="search-pill"
        placeholder="搜索卡名 / 别名 / 末四位"
        style="margin-right: auto; max-width: 300px"
        @keyup.enter="load"
        @change="load"
      />
      <el-space wrap>
        <el-button :loading="scanning" @click="scan">
          <el-icon style="margin-right: 4px"><Refresh /></el-icon>
          刷新计划与提醒
        </el-button>
        <el-button @click="accountDialog.open()">
          <el-icon style="margin-right: 4px"><OfficeBuilding /></el-icon>
          新增账户
        </el-button>
        <el-button type="primary" :disabled="!accounts.length" @click="cardDialog.open()">
          <el-icon style="margin-right: 4px"><Plus /></el-icon>
          新增信用卡
        </el-button>
      </el-space>
    </div>

    <div class="cards">
      <div class="stat">
        <div class="label">
          <span>本月已扣（{{ baseCurrency }}）</span>
          <el-icon style="color: #60a5fa"><Money /></el-icon>
        </div>
        <div class="value" style="color: #60a5fa">{{ monthPaid }}</div>
      </div>
      <div class="stat">
        <div class="label">
          <span>未来应扣（{{ baseCurrency }}）</span>
          <el-icon style="color: #818cf8"><Calendar /></el-icon>
        </div>
        <div class="value" style="color: #818cf8">{{ upcomingTotal }}</div>
      </div>
      <div class="stat">
        <div class="label">
          <span>待确认扣费</span>
          <el-icon :style="{ color: pending.length ? '#f59e0b' : '#34d399' }"><QuestionFilled /></el-icon>
        </div>
        <div class="value" :class="pending.length ? 'warn' : 'ok'">{{ pending.length }}</div>
      </div>
      <div class="stat">
        <div class="label">
          <span>余额不足</span>
          <el-icon :style="{ color: shortCount ? '#f87171' : '#34d399' }"><Warning /></el-icon>
        </div>
        <div class="value" :class="shortCount ? 'danger' : 'ok'">{{ shortCount }}</div>
      </div>
    </div>

    <div v-if="pending.length" class="panel pending-panel">
      <div class="pending-head">
        <el-icon><QuestionFilled /></el-icon>
        <h3 style="margin: 0">待确认扣费 · 这些订阅已到扣费日，是否已扣费成功？</h3>
        <el-popconfirm
          title="把这些全部标记为已扣费？"
          @confirm="confirmAll"
        >
          <template #reference>
            <el-button size="small" :loading="batching">全部标记已扣费</el-button>
          </template>
        </el-popconfirm>
      </div>
      <div v-for="row in pending" :key="row.id" class="pending-row">
        <span class="pending-card">{{ row.card_display_name }}</span>
        <span class="pending-name">{{ row.subscription_name || "手工补录" }}</span>
        <span :class="['pending-date', row.overdue_days > 0 ? 'danger' : 'muted']">
          {{ row.planned_date }}
          <template v-if="row.overdue_days > 0">· 已逾期 {{ row.overdue_days }} 天</template>
        </span>
        <span class="pending-amount">{{ row.currency }} {{ money(row.amount) }}</span>
        <ChargeConfirmActions :charge="row" @done="load" />
      </div>
    </div>

    <div v-if="!cardList.length" class="panel empty-pick">
      <h3>还没有信用卡</h3>
      <p class="muted">
        先建一个持卡账户（如“账户A · 招商银行”），再往账户下添加信用卡，然后给每张卡挂订阅扣费。
      </p>
      <div style="margin-top: 14px">
        <el-button type="primary" @click="accountDialog.open()">新增持卡账户</el-button>
      </div>
    </div>

    <template v-for="group in grouped" :key="group.name">
      <div class="group-title">
        {{ group.name }}
        <span v-if="group.issuer" class="muted">· {{ group.issuer }}</span>
      </div>
      <div v-for="card in group.cards" :key="card.id" class="panel card-panel">
        <div class="card-head">
          <el-icon style="font-size: 18px; color: #818cf8"><CreditCard /></el-icon>
          <span class="card-name">{{ card.name }}</span>
          <el-tag v-if="card.alias" size="small" type="primary" effect="light">{{ card.alias }}</el-tag>
          <span class="card-mask">{{ revealed[card.id] || card.masked_number || "未保存卡号" }}</span>
          <el-button
            v-if="card.pan_stored && !revealed[card.id]"
            size="small"
            text
            @click="reveal(card)"
          >
            <el-icon style="margin-right: 2px"><View /></el-icon>显示卡号
          </el-button>
          <template v-if="revealed[card.id]">
            <el-button size="small" text @click="copyNumber(card)">复制</el-button>
            <el-button size="small" text @click="hide(card.id)">隐藏</el-button>
          </template>
          <el-tag v-if="card.status === 'archived'" size="small" type="info">已归档</el-tag>
          <span style="margin-left: auto"></span>
          <el-tag :type="stateTag(card.balance_state)" effect="light">
            {{ stateText(card) }}
          </el-tag>
        </div>

        <div class="card-grid">
          <div>
            <div class="k">{{ card.balance_mode === "account" ? "账户余额" : "当前余额" }}</div>
            <div class="v">
              <template v-if="card.balance_mode === 'account'">跟随账户 · </template>
              {{ card.balance_currency || card.currency }} {{ money(card.balance) }}
              <span class="muted" style="font-size: 12px">
                · {{ card.balance_updated_at ? card.balance_updated_at.slice(0, 10) + " 更新" : "未维护" }}
              </span>
            </div>
          </div>
          <div>
            <div class="k">未来 {{ card.due_days }} 天应扣</div>
            <div class="v" :class="card.balance_state === 'short' ? 'danger' : ''">
              {{ card.currency }} {{ money(card.due_total) }} · {{ card.due_count }} 笔
            </div>
          </div>
          <div>
            <div class="k">下次扣费</div>
            <div class="v">
              <template v-if="card.next_charge_date">
                {{ card.next_charge_date }} {{ card.next_charge_name }}
              </template>
              <span v-else class="muted">—</span>
            </div>
          </div>
          <div>
            <div class="k">订阅</div>
            <div class="v">
              <template v-if="card.subscription_count">{{ card.subscription_count }} 个在用</template>
              <span v-else class="muted">—</span>
            </div>
          </div>
        </div>

        <div v-if="card.notes" class="card-notes muted" :title="card.notes">备注：{{ card.notes }}</div>

        <div class="card-foot">
          <el-button size="small" type="primary" plain @click="openBalance(card)">
            {{ card.balance_mode === "account" ? "更新账户余额" : "更新余额" }}
          </el-button>
          <el-button size="small" @click="subDialog.open(null, card.id)">添加订阅</el-button>
          <el-button size="small" @click="goSubs(card.id)">查看订阅</el-button>
          <el-button size="small" @click="goCharges(card.id)">扣费记录</el-button>
          <el-button size="small" @click="cardDialog.open(card)">编辑</el-button>
          <el-popconfirm
            :title="`删除 ${card.name}？其订阅与扣费记录会一并删除，卡号也会从保险库清除。`"
            width="280"
            @confirm="removeCard(card)"
          >
            <template #reference>
              <el-button size="small" type="danger" text>删除</el-button>
            </template>
          </el-popconfirm>
        </div>
      </div>
    </template>

    <div v-if="accounts.length" class="panel account-panel">
      <h3>持卡账户</h3>
      <div v-for="a in accounts" :key="a.id" class="account-block">
        <div class="account-row">
          <span class="account-name" :title="a.name">{{ a.name }}</span>
          <span class="account-issuer muted" :title="a.issuer || ''">{{ a.issuer || "—" }}</span>
          <span class="account-holder muted" :title="a.holder || ''">{{ a.holder || "—" }}</span>
          <span class="account-count muted">{{ a.card_count }} 张卡</span>
          <span class="account-actions">
            <el-button size="small" text @click="cardDialog.open(null, a.id)">加卡</el-button>
            <el-button size="small" text @click="accountDialog.open(a)">编辑</el-button>
            <el-popconfirm :title="`删除账户 ${a.name}？`" @confirm="removeAccount(a)">
              <template #reference>
                <el-button size="small" text type="danger">删除</el-button>
              </template>
            </el-popconfirm>
          </span>
        </div>
        <div class="account-mode">
          <template v-if="a.balance_mode === 'account'">
            <el-tag size="small" effect="light">跟随账户</el-tag>
            <span>{{ a.currency }} {{ money(a.balance) }}</span>
            <span class="muted">{{ a.balance_updated_at ? a.balance_updated_at.slice(0, 10) + " 更新" : "未维护" }}</span>
            <span class="muted">未来 {{ a.due_days }} 天应扣 {{ a.currency }} {{ money(a.due_total) }}</span>
            <el-tag size="small" :type="stateTag(a.balance_state)" effect="light">{{ accountStateText(a) }}</el-tag>
            <el-button size="small" text @click="balanceDialog.openAccount(a)">更新余额</el-button>
          </template>
          <template v-else>
            <el-tag size="small" type="info" effect="light">各卡独立</el-tag>
            <span class="muted">余额写在每张信用卡上，不跟这个账户。</span>
          </template>
        </div>
      </div>
    </div>

    <CardAccountDialog ref="accountDialog" @saved="load" />
    <CardDialog ref="cardDialog" :accounts="accounts" @saved="load" />
    <BalanceUpdateDialog ref="balanceDialog" @saved="load" />
    <SubscriptionDialog ref="subDialog" :cards="cardList" @saved="load" />
  </div>
</template>

<script setup>
import { computed, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { api } from "../api";
import { usePageLoad } from "../usePageLoad";
import BalanceUpdateDialog from "../components/BalanceUpdateDialog.vue";
import CardAccountDialog from "../components/CardAccountDialog.vue";
import CardDialog from "../components/CardDialog.vue";
import ChargeConfirmActions from "../components/ChargeConfirmActions.vue";
import SubscriptionDialog from "../components/SubscriptionDialog.vue";
import { balanceStateLabel, money, monthEndISO, monthStartISO } from "../labels";

const router = useRouter();
const accounts = ref([]);
const cardList = ref([]);
const pending = ref([]);
const keyword = ref("");
const baseCurrency = ref("USD");
const monthPaid = ref("0.00");
const upcomingTotal = ref("0.00");
const shortCount = ref(0);
const scanning = ref(false);
const batching = ref(false);
const revealed = reactive({});

const accountDialog = ref();
const cardDialog = ref();
const balanceDialog = ref();
const subDialog = ref();

const grouped = computed(() => {
  const buckets = new Map();
  cardList.value.forEach((card) => {
    const name = card.card_account_name || "未分组";
    if (!buckets.has(name)) {
      buckets.set(name, { name, issuer: card.card_account_issuer, cards: [] });
    }
    buckets.get(name).cards.push(card);
  });
  return [...buckets.values()];
});

function stateTag(state) {
  if (state === "short") return "danger";
  if (state === "sufficient") return "success";
  return "info";
}

function stateText(card) {
  const ccy = card.balance_currency || card.currency;
  if (card.balance_mode === "account") {
    if (card.balance_state === "short") return `账户余额不足 · 缺口 ${ccy} ${money(card.gap)}`;
    if (card.balance_state === "sufficient") return "账户余额充足";
    if (card.balance_state === "unknown") return "账户余额未维护";
  }
  if (card.balance_state === "short") {
    return `${balanceStateLabel.short} · 缺口 ${ccy} ${money(card.gap)}`;
  }
  return balanceStateLabel[card.balance_state] || "—";
}

function accountStateText(account) {
  if (account.balance_state === "short") {
    return `不足 · 缺口 ${account.currency} ${money(account.gap)}`;
  }
  if (account.balance_state === "sufficient") return "充足";
  if (account.balance_state === "unknown") return "未维护";
  return "各卡独立";
}

function openBalance(card) {
  if (card.balance_mode === "account") {
    const account = accounts.value.find((item) => item.id === card.card_account_id);
    if (account) {
      balanceDialog.value.openAccount(account);
      return;
    }
  }
  balanceDialog.value.open(card);
}

async function load() {
  try {
    const [accs, cards, pend, upcoming, stats] = await Promise.all([
      api.cardAccounts(),
      api.cards({ q: keyword.value.trim() }),
      api.pendingCardCharges(),
      api.cardsUpcoming(),
      api.cardStats({
        granularity: "month",
        basis: "actual",
        start: monthStartISO(),
        end: monthEndISO(),
      }),
    ]);
    accounts.value = accs;
    cardList.value = cards;
    pending.value = pend;
    shortCount.value = upcoming.short_count;
    upcomingTotal.value = upcoming.cards
      .reduce((sum, c) => sum + Number(c.due_total || 0), 0)
      .toFixed(2);
    baseCurrency.value = stats.base_currency;
    monthPaid.value = Number(stats.totals.actual_base || 0).toFixed(2);
    Object.keys(revealed).forEach((k) => delete revealed[k]);
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function scan() {
  scanning.value = true;
  try {
    const res = await api.scanCards();
    ElMessage.success(`已补齐 ${res.created} 条扣费计划`);
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    scanning.value = false;
  }
}

async function confirmAll() {
  batching.value = true;
  try {
    const res = await api.confirmCardChargesBatch({
      ids: pending.value.map((r) => r.id),
      result: "paid",
    });
    ElMessage.success(`已确认 ${res.done.length} 笔`);
    if (res.failed.length) ElMessage.warning(`${res.failed.length} 笔未能确认`);
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    batching.value = false;
  }
}

async function reveal(card) {
  try {
    const res = await api.cardNumber(card.id);
    revealed[card.id] = res.number.replace(/(.{4})/g, "$1 ").trim();
    window.setTimeout(() => delete revealed[card.id], 15000);
  } catch (e) {
    ElMessage.error(e.message);
  }
}

function hide(id) {
  delete revealed[id];
}

async function copyNumber(card) {
  try {
    await navigator.clipboard.writeText((revealed[card.id] || "").replace(/\s/g, ""));
    ElMessage.success("卡号已复制");
  } catch {
    ElMessage.warning("复制失败，请手动选择");
  }
}

async function removeCard(card) {
  try {
    await api.deleteCard(card.id);
    ElMessage.success("已删除");
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  }
}

async function removeAccount(account) {
  try {
    await api.deleteCardAccount(account.id);
    ElMessage.success("已删除");
    await load();
  } catch (e) {
    ElMessage.error(e.message);
  }
}

function goSubs(cardId) {
  router.push({ path: "/card-subscriptions", query: { card_id: cardId } });
}

function goCharges(cardId) {
  router.push({ path: "/card-charges", query: { card_id: cardId } });
}

usePageLoad(load);
</script>

<style scoped>
.page-fill {
  overflow-y: auto;
}
.pending-panel {
  border-color: #fcd34d;
}
.pending-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--warn);
}
.pending-head h3 {
  font-size: 14px;
  color: var(--warn);
}
.pending-head .el-button {
  margin-left: auto;
}
.pending-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 9px 0;
  border-top: 1px solid var(--line);
  font-size: 13px;
}
.pending-card {
  width: 220px;
  color: var(--text-sub);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pending-name {
  flex: 1;
  min-width: 0;
  font-weight: 600;
}
.pending-date {
  width: 180px;
  font-size: 12px;
}
.pending-amount {
  width: 110px;
  text-align: right;
}
.group-title {
  margin: 4px 2px 8px;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--text-soft);
}
.card-panel {
  padding: 16px 18px;
}
.card-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
  flex-wrap: wrap;
}
.card-name {
  font-size: 15px;
  font-weight: 700;
}
.card-mask {
  font-family: "Consolas", "Menlo", monospace;
  font-size: 13px;
  color: var(--text-sub);
}
.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 12px;
}
.card-grid .k {
  font-size: 12px;
  color: var(--text-sub);
}
.card-grid .v {
  margin-top: 4px;
  font-size: 13px;
  font-weight: 600;
}
.card-notes {
  margin-top: 12px;
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-foot {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
}
.account-panel .account-row {
  display: grid;
  grid-template-columns: minmax(180px, 1.8fr) minmax(96px, 1fr) minmax(72px, 1fr) auto auto;
  align-items: center;
  column-gap: 16px;
  padding: 8px 0;
  border-top: 1px solid var(--line);
  font-size: 13px;
}
.account-name,
.account-issuer,
.account-holder {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.account-name {
  font-weight: 600;
}
.account-count {
  white-space: nowrap;
}
.account-actions {
  display: flex;
  justify-content: flex-end;
  white-space: nowrap;
}
.account-mode {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding: 0 0 10px;
  font-size: 13px;
}
</style>
