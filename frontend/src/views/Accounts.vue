<template>
  <div class="page-fill">
    <div class="page-head">
      <h2>平台与账户</h2>
      <el-space>
        <el-button @click="openProvider()">
          <el-icon style="margin-right: 4px"><Plus /></el-icon>
          新增平台
        </el-button>
        <el-button type="primary" @click="openAccount()">
          <el-icon style="margin-right: 4px"><UserFilled /></el-icon>
          新增账户
        </el-button>
      </el-space>
    </div>

    <!-- 顶部 3D 统计卡片 -->
    <div class="cards">
      <div class="stat">
        <div class="label">
          <span>平台账户数</span>
          <el-icon style="color: #60a5fa"><OfficeBuilding /></el-icon>
        </div>
        <div class="value" style="color: #60a5fa">{{ accounts.length }}</div>
      </div>
      <div class="stat" v-for="row in balanceByCcy" :key="row.currency">
        <div class="label">
          <span>{{ row.currency }} 余额合计</span>
          <el-icon style="color: #34d399"><Wallet /></el-icon>
        </div>
        <div class="value" style="color: #34d399">{{ row.amount }}</div>
      </div>
      <div class="stat">
        <div class="label">
          <span>低于预警</span>
          <el-icon :style="{ color: warnCount ? '#f87171' : '#34d399' }"><Warning /></el-icon>
        </div>
        <div class="value" :class="warnCount ? 'danger' : 'ok'">{{ warnCount }}</div>
      </div>
    </div>

    <!-- 左右双栏空间布局 -->
    <div class="two-col">
      <div class="panel" style="overflow-y: auto">
        <h3>平台与账户层级</h3>
        <el-tree
          :data="tree"
          :props="{ label: 'label', children: 'children' }"
          highlight-current
          default-expand-all
          @node-click="onNode"
        >
          <template #default="{ data: node }">
            <span style="display: flex; align-items: center; gap: 8px; font-size: 13px">
              <el-icon :style="{ color: node.kind === 'provider' ? '#818cf8' : '#38bdf8' }">
                <OfficeBuilding v-if="node.kind === 'provider'" />
                <User v-else />
              </el-icon>
              <span>{{ node.label }}</span>
            </span>
          </template>
        </el-tree>
      </div>

      <div class="account-col">
        <div v-if="!account && !provider" class="panel empty-pick">
          <h3>选择平台或账户</h3>
          <p class="muted">从左侧层级点选账户后，这里显示余额、名下资产和流水。</p>
        </div>

        <div v-if="account" class="panel">
          <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 12px">
            <div>
              <h3 style="margin-bottom: 6px">{{ account.provider_name }} / {{ account.name }}</h3>
              <p class="muted" style="margin: 0; font-size: 13px">
                登录标识：<span style="color: #4b5568">{{ account.login_id || "—" }}</span> · 币种
                <span style="color: #4b5568">{{ account.currency }}</span> · 预警阈值
                <span style="color: #4b5568">{{ account.low_balance_threshold }}</span>
              </p>
            </div>
            <div style="text-align: right">
              <span style="font-size: 12px; color: var(--text-sub)">当前余额</span>
              <div style="font-size: 26px; font-weight: 750; color: #34d399; line-height: 1.2">
                {{ account.currency }} {{ account.balance }}
              </div>
            </div>
          </div>
          <el-space wrap style="margin-top: 14px">
            <el-button size="small" type="primary" @click="doRecharge">快速充值</el-button>
            <el-button size="small" @click="$router.push('/payments')">带凭证缴费</el-button>
            <el-button size="small" @click="doAdjust">手动调整</el-button>
            <el-button size="small" @click="openAccount(account)">编辑账户</el-button>
            <el-button size="small" type="danger" @click="delAccount">删除账户</el-button>
          </el-space>
        </div>

        <div v-else-if="provider" class="panel">
          <h3>{{ provider.name }}</h3>
          <p class="muted" style="font-size: 13px">{{ provider.website || "无官网" }} · {{ provider.notes || "无备注" }}</p>
          <el-space style="margin-top: 12px">
            <el-button size="small" @click="openProvider(provider)">编辑平台</el-button>
            <el-button size="small" type="danger" @click="delProvider">删除平台</el-button>
          </el-space>
        </div>

        <div v-if="account || provider" class="panel fill-table">
          <h3>名下资产清单</h3>
          <TableFill :data="assets" size="small" scrollbar-always-on>
            <el-table-column prop="nickname" label="昵称" min-width="140" />
            <el-table-column label="类型" width="110">
              <template #default="{ row }">{{ assetTypeLabel[row.type] || row.type }}</template>
            </el-table-column>
            <el-table-column prop="next_renewal" label="到期日" width="120" />
            <el-table-column label="价格" width="140">
              <template #default="{ row }">
                <span style="font-weight: 600; color: #4b5568">{{ row.currency }} {{ row.price }} / {{ row.billing_cycle_label }}</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag size="small" :type="row.status === 'active' ? 'success' : 'info'">{{ assetStatusLabel[row.status] || row.status }}</el-tag>
              </template>
            </el-table-column>
          </TableFill>
        </div>

        <div v-if="account" class="panel fill-table">
          <h3>余额流水历史</h3>
          <TableFill :data="txns" size="small" scrollbar-always-on>
            <el-table-column prop="date" label="日期" width="120" />
            <el-table-column label="类型" width="140">
              <template #default="{ row }">{{ txnTypeLabel[row.type] || row.type }}</template>
            </el-table-column>
            <el-table-column label="金额" width="120">
              <template #default="{ row }">
                <span :style="{ color: Number(row.amount) >= 0 ? '#34d399' : '#fb7185', fontWeight: '600' }">
                  {{ formatSigned(row.amount) }}
                </span>
              </template>
            </el-table-column>
            <el-table-column label="余额后" width="120">
              <template #default="{ row }">{{ formatAmount(row.balance_after) }}</template>
            </el-table-column>
            <el-table-column prop="notes" label="备注" />
          </TableFill>
        </div>
      </div>
    </div>

    <!-- 平台弹窗 -->
    <el-dialog v-model="pVis" :title="pForm.id ? '编辑平台' : '新增平台'" width="460px">
      <el-form label-width="80px">
        <el-form-item label="名称"><el-input v-model="pForm.name" placeholder="如 ByteVirt" /></el-form-item>
        <el-form-item label="官网"><el-input v-model="pForm.website" placeholder="https://..." /></el-form-item>
        <el-form-item label="备注"><el-input v-model="pForm.notes" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pVis = false">取消</el-button>
        <el-button type="primary" @click="saveProvider">保存</el-button>
      </template>
    </el-dialog>

    <!-- 账户弹窗 -->
    <el-dialog v-model="aVis" :title="aForm.id ? '编辑账户' : '新增账户'" width="500px">
      <el-form label-width="100px">
        <el-form-item label="平台">
          <el-select v-model="aForm.provider_id" :disabled="!!aForm.id" style="width: 100%">
            <el-option v-for="p in providers" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="账户名"><el-input v-model="aForm.name" placeholder="如 主号、备用1" /></el-form-item>
        <el-form-item label="登录标识"><el-input v-model="aForm.login_id" placeholder="邮箱或用户名，不填密码" /></el-form-item>
        <el-form-item label="币种"><el-input v-model="aForm.currency" /></el-form-item>
        <el-form-item v-if="!aForm.id" label="初始余额">
          <el-input-number v-model="aForm.balance" :precision="2" style="width: 100%" />
        </el-form-item>
        <el-form-item label="预警阈值">
          <el-input-number v-model="aForm.low_balance_threshold" :precision="2" style="width: 100%" />
        </el-form-item>
        <el-form-item label="备注"><el-input v-model="aForm.notes" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="aVis = false">取消</el-button>
        <el-button type="primary" @click="saveAccount">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { api } from "../api";
import { assetStatusLabel, assetTypeLabel, txnTypeLabel } from "../labels";
import TableFill from "../components/TableFill.vue";
import { usePageLoad } from "../usePageLoad";

const providers = ref([]);
const accounts = ref([]);
const tree = ref([]);
const provider = ref(null);
const account = ref(null);
const assets = ref([]);
const txns = ref([]);
const pVis = ref(false);
const aVis = ref(false);
const pForm = ref({});
const aForm = ref({});

const balanceByCcy = computed(() => {
  const map = {};
  for (const a of accounts.value) {
    map[a.currency] = (map[a.currency] || 0) + Number(a.balance || 0);
  }
  return Object.entries(map).map(([currency, amount]) => ({ currency, amount: amount.toFixed(2) }));
});
const warnCount = computed(
  () => accounts.value.filter((a) => Number(a.balance) < Number(a.low_balance_threshold)).length
);

function formatAmount(value) {
  const num = Number(value);
  return Number.isFinite(num) ? num.toFixed(2) : value;
}

function formatSigned(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return value;
  const text = num.toFixed(2);
  return num > 0 ? `+${text}` : text;
}

async function load() {
  providers.value = await api.providers();
  accounts.value = await api.accounts();
  tree.value = providers.value.map((p) => ({
    ...p,
    kind: "provider",
    label: p.name,
    children: accounts.value
      .filter((a) => a.provider_id === p.id)
      .map((a) => ({ ...a, kind: "account", label: `${a.name}  ${a.currency} ${a.balance}` })),
  }));
}

async function onNode(node) {
  if (node.kind === "provider") {
    provider.value = node;
    account.value = null;
    assets.value = await api.assets({ provider_id: node.id });
    txns.value = [];
  } else {
    account.value = node;
    provider.value = providers.value.find((p) => p.id === node.provider_id);
    assets.value = await api.assets({ account_id: node.id });
    txns.value = await api.txns(node.id);
  }
}

function openProvider(row) {
  pForm.value = row ? { id: row.id, name: row.name, website: row.website, notes: row.notes } : { name: "", website: "", notes: "" };
  pVis.value = true;
}

async function saveProvider() {
  if (pForm.value.id) await api.updateProvider(pForm.value.id, pForm.value);
  else await api.createProvider(pForm.value);
  pVis.value = false;
  ElMessage.success("已保存");
  load();
}

function openAccount(row) {
  aForm.value = row
    ? { ...row }
    : {
        provider_id: provider.value?.id,
        name: "",
        login_id: "",
        currency: "USD",
        balance: 0,
        low_balance_threshold: 0,
        notes: "",
      };
  aVis.value = true;
}

async function saveAccount() {
  if (aForm.value.id) {
    await api.updateAccount(aForm.value.id, {
      name: aForm.value.name,
      login_id: aForm.value.login_id,
      currency: aForm.value.currency,
      low_balance_threshold: aForm.value.low_balance_threshold,
      notes: aForm.value.notes,
    });
  } else {
    await api.createAccount(aForm.value);
  }
  aVis.value = false;
  ElMessage.success("已保存");
  await load();
}

async function doRecharge() {
  const { value } = await ElMessageBox.prompt("充值金额（正数，不计入支出）", "充值", { inputPattern: /.+/, inputErrorMessage: "请输入金额" });
  await api.recharge(account.value.id, { amount: Number(value) });
  ElMessage.success("充值完成");
  account.value = await api.accounts().then((xs) => xs.find((x) => x.id === account.value.id));
  txns.value = await api.txns(account.value.id);
  load();
}

async function doAdjust() {
  const { value } = await ElMessageBox.prompt("调整金额（正加负减）", "手动调整", { inputPattern: /.+/, inputErrorMessage: "请输入金额" });
  await api.adjust(account.value.id, { amount: Number(value) });
  ElMessage.success("已调整");
  account.value = (await api.accounts()).find((x) => x.id === account.value.id);
  txns.value = await api.txns(account.value.id);
  load();
}

async function delAccount() {
  await ElMessageBox.confirm("确认删除该账户？须先清空未归档资产。", "删除账户", { type: "warning" });
  await api.deleteAccount(account.value.id);
  account.value = null;
  ElMessage.success("已删除");
  load();
}

async function delProvider() {
  await ElMessageBox.confirm("确认删除该平台？须先无账户。", "删除平台", { type: "warning" });
  await api.deleteProvider(provider.value.id);
  provider.value = null;
  ElMessage.success("已删除");
  load();
}

usePageLoad(load);
</script>
