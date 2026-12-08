<template>
  <div class="page-fill">
    <div class="page-head">
      <h2>缴费记录</h2>
      <el-space>
        <el-date-picker v-model="month" type="month" value-format="YYYY-MM" @change="load" />
        <el-select v-model="kind" clearable placeholder="全部类型" style="width: 140px" @change="load">
          <el-option v-for="(lab, val) in kindLabel" :key="val" :label="lab" :value="val" />
        </el-select>
        <el-button type="primary" @click="open()">
          <el-icon style="margin-right: 4px"><Plus /></el-icon>
          登记缴费
        </el-button>
      </el-space>
    </div>
    <p class="muted" style="margin-top: -10px; margin-bottom: 18px; font-size: 13px">
      分类记账：<b style="color: #60a5fa">余额充值</b> 必须关联平台账户并增加余额；
      <b style="color: #a78bfa">续费</b> 必须关联机器；
      <b style="color: #34d399">购买新增</b> 可关联账户与新增资产。
    </p>

    <!-- 缴费列表面板 -->
    <div class="panel fill-table">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px">
        <h3 style="margin: 0">本月缴费实付明细</h3>
        <div style="font-size: 14px; color: var(--text-sub)">
          实付合计（本位币，含手续费）：<span style="font-size: 20px; font-weight: 750; color: #34d399">{{ data.total_base }}</span>
        </div>
      </div>

      <TableFill :data="data.items || []" size="small" scrollbar-always-on>
        <el-table-column prop="paid_date" label="日期" width="110" />
        <el-table-column label="分类" width="110">
          <template #default="{ row }">
            <el-tag
              size="small"
              :type="row.kind === 'recharge' ? 'primary' : row.kind === 'renewal' ? 'warning' : row.kind === 'new_order' ? 'success' : 'info'"
            >
              {{ kindLabel[row.kind] || row.kind }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="标题" min-width="140" />
        <el-table-column label="平台 / 账户" min-width="170">
          <template #default="{ row }">
            <span style="color: #4b5568">{{ row.provider_name || "—" }} / {{ row.account_name || "—" }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="asset_nickname" label="关联资产" width="140" />
        <el-table-column label="实付金额" width="180">
          <template #default="{ row }">
            <span style="font-weight: 600; color: #1d2433">{{ row.currency }} {{ row.amount }}</span>
            <span style="color: #8b93a7; font-size: 11px"> → {{ row.amount_base }}</span>
          </template>
        </el-table-column>
        <el-table-column label="手续费" width="170">
          <template #default="{ row }">
            <span style="font-weight: 600; color: #1d2433">{{ row.fee_currency || row.currency }} {{ row.fee || 0 }}</span>
            <span v-if="Number(row.fee)" style="color: #8b93a7; font-size: 11px"> → {{ row.fee_base }}</span>
          </template>
        </el-table-column>
        <el-table-column label="出款账户" min-width="170">
          <template #default="{ row }">
            <span class="pay-acc">
              <img v-if="row.pay_account_icon_url" :src="row.pay_account_icon_url" alt="" />
              <el-icon v-else style="color: #818cf8"><Wallet /></el-icon>
              <span>{{ row.pay_account_name || channelLabel[row.channel] || "—" }}</span>
              <span v-if="row.pay_account_platform" class="muted"> · {{ row.pay_account_platform }}</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="凭证" width="80">
          <template #default="{ row }">
            <el-tag v-if="row.file_count" size="small" type="success">{{ row.file_count }} 张</el-tag>
            <span v-else class="muted">无</span>
          </template>
        </el-table-column>
        <el-table-column prop="notes" label="备注" min-width="120" show-overflow-tooltip />
        <el-table-column width="140" class-name="col-ops">
          <template #default="{ row }">
            <el-button link type="primary" @click="open(row)">凭证详情</el-button>
            <el-button link type="danger" @click="del(row)">删除</el-button>
          </template>
        </el-table-column>
      </TableFill>
    </div>

    <!-- 登记 / 编辑缴费弹窗 -->
    <el-dialog v-model="vis" :title="form.id ? '缴费凭证详情' : '登记真实缴费'" width="660px">
      <el-form label-width="110px">
        <el-form-item label="缴费分类">
          <el-select v-model="form.kind" :disabled="!!form.id" style="width: 100%" @change="onKind">
            <el-option v-for="(lab, val) in kindLabel" :key="val" :label="lab" :value="val" />
          </el-select>
        </el-form-item>
        <el-form-item label="项目标题"><el-input v-model="form.title" :placeholder="kindLabel[form.kind] || ''" /></el-form-item>
        <el-form-item v-if="showAccount" :label="form.kind === 'recharge' ? '充值到平台账户' : '平台账户'">
          <el-select v-model="form.account_id" filterable :disabled="!!form.id" style="width: 100%" @change="onAccount">
            <el-option
              v-for="a in accounts"
              :key="a.id"
              :label="`${a.provider_name} / ${a.name}　余额 ${a.currency} ${a.balance}`"
              :value="a.id"
            />
          </el-select>
          <p v-if="pickedAccount" class="muted" style="margin: 6px 0 0; font-size: 13px">
            账户当前余额 <b style="color: #34d399">{{ pickedAccount.currency }} {{ pickedAccount.balance }}</b>
            <span v-if="Number(pickedAccount.balance) < Number(pickedAccount.low_balance_threshold)" class="warn">
              （已低于预警阈值 {{ pickedAccount.low_balance_threshold }}）
            </span>
          </p>
        </el-form-item>
        <el-form-item v-if="showAsset" :required="form.kind === 'renewal'" label="关联资产">
          <el-select
            v-model="form.asset_id"
            :clearable="form.kind !== 'renewal'"
            filterable
            :disabled="!!form.id"
            placeholder="搜索昵称或服务号"
            style="width: 100%"
            @change="onAsset"
          >
            <el-option
              v-for="x in assetOptions"
              :key="x.id"
              :label="assetOptionLabel(x)"
              :value="x.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="实付金额">
          <el-input-number v-model="form.amount" :precision="2" :min="0.01" :disabled="!!form.id" style="width: 100%" />
        </el-form-item>
        <el-form-item label="手续费">
          <el-input-number
            v-model="form.fee"
            :precision="2"
            :min="0"
            :step="0.1"
            placeholder="如 USDT 网络费 0.5，没有则填 0"
            style="width: 100%"
          />
          <p class="muted" style="margin: 6px 0 0; font-size: 12px">如 USDT 网络费 0.5，没有则填 0。手续费计入支出，不改变平台账户余额。</p>
        </el-form-item>
        <el-form-item label="结算币种"><el-input v-model="form.currency" :disabled="!!form.id" /></el-form-item>
        <el-form-item label="出款账户">
          <el-select v-model="form.pay_account_id" clearable filterable placeholder="选择支付宝 / USDT / 交易所" style="width: 100%">
            <el-option
              v-for="p in payAccounts"
              :key="p.id"
              :label="`${p.platform} / ${p.name}`"
              :value="p.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="支付单号 / Hash"><el-input v-model="form.reference" placeholder="如 支付宝交易号、TxHash" /></el-form-item>
        <el-form-item label="付款日期">
          <el-date-picker v-model="form.paid_date" value-format="YYYY-MM-DD" :disabled="!!form.id" style="width: 100%" />
        </el-form-item>
        <el-form-item v-if="form.kind === 'renewal' && !form.id" label="续费期数">
          <el-input-number v-model="form.cycles" :min="1" :max="24" />
        </el-form-item>
        <el-form-item v-if="form.kind === 'renewal' && !form.id" label="同时续期资产">
          <el-switch v-model="form.apply_renew" />
          <span class="muted" style="margin-left: 10px; font-size: 12px; line-height: 1.5">
            关闭则只记账，不改到期日。打开后只按上面的续费期数顺延一次：月缴 1 期就是加 1 个月，不会再多加一期。
            <template v-if="renewPreview">
              到期日 {{ renewPreview.from }} 将变为 {{ renewPreview.to }}。
            </template>
          </span>
        </el-form-item>
        <el-form-item label="记账备注"><el-input v-model="form.notes" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="付款凭证">
          <input type="file" multiple accept=".png,.jpg,.jpeg,.webp,.gif,.bmp,.pdf" @change="onPick" />
          <div v-if="form.files?.length" class="receipts">
            <div v-for="f in form.files" :key="f.id" class="receipt">
              <el-image
                v-if="isImage(f)"
                :src="f.url"
                :preview-src-list="form.files.filter(isImage).map((x) => x.url)"
                fit="cover"
                style="width: 88px; height: 88px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.15)"
              />
              <a v-else :href="f.url" target="_blank" style="color: #818cf8; font-size: 12px">{{ f.original_name }}</a>
              <el-button link type="danger" @click="delFile(f)">删除</el-button>
            </div>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="vis = false">关闭</el-button>
        <el-button v-if="!form.id" type="primary" :loading="saving" :disabled="saving" @click="save">保存登记</el-button>
        <el-button v-else type="primary" @click="saveMeta">保存备注</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { api } from "../api";
import { addBillingCyclesISO, channelLabel, cycleName, kindLabel } from "../labels";
import TableFill from "../components/TableFill.vue";
import { usePageLoad } from "../usePageLoad";

const now = new Date();
const month = ref(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`);
const kind = ref("");
const data = ref({ items: [], total_base: 0 });
const accounts = ref([]);
const payAccounts = ref([]);
const assets = ref([]);
const vis = ref(false);
const saving = ref(false);
const form = ref({});
const pendingFiles = ref([]);

const showAccount = computed(() => ["recharge", "new_order", "other"].includes(form.value.kind));
const showAsset = computed(() => ["renewal", "new_order"].includes(form.value.kind));
const pickedAccount = computed(() => accounts.value.find((a) => a.id === form.value.account_id));
const assetOptions = computed(() => {
  if (form.value.kind === "new_order" && form.value.account_id) {
    return assets.value.filter((x) => x.account_id === form.value.account_id);
  }
  return assets.value.filter((x) => x.status !== "archived");
});
const renewPreview = computed(() => {
  if (form.value.kind !== "renewal" || form.value.id || !form.value.apply_renew || !form.value.asset_id) return null;
  const asset = assets.value.find((x) => x.id === form.value.asset_id);
  if (!asset?.next_renewal) return null;
  const cycles = Number(form.value.cycles || 1);
  const cycle = asset.billing_cycle || "monthly";
  return {
    from: asset.next_renewal,
    to: addBillingCyclesISO(asset.next_renewal, cycle, cycles),
    cycles,
    cycleLabel: cycleName(cycle),
  };
});

function assetOptionLabel(x) {
  const sid = String(x.service_id || "").trim();
  const parts = [x.nickname];
  if (sid) parts.push(sid);
  parts.push(`${x.provider_name || "—"}/${x.account_name || "—"}`);
  parts.push(`${x.currency} ${x.price} / ${x.billing_cycle_label || ""}`);
  return parts.join("　");
}

function isImage(f) {
  return (f.mime || "").startsWith("image/") || /\.(png|jpe?g|webp|gif|bmp)$/i.test(f.original_name || "");
}

async function load() {
  const [y, m] = month.value.split("-").map(Number);
  data.value = await api.payments({ year: y, month: m, kind: kind.value });
  accounts.value = await api.accounts();
  payAccounts.value = await api.payAccounts();
  assets.value = await api.assets({ status: "" });
}

function open(row) {
  pendingFiles.value = [];
  if (row) {
    form.value = { ...row, fee: row.fee == null ? 0 : Number(row.fee) };
  } else {
    form.value = {
      kind: "recharge",
      title: "",
      account_id: accounts.value[0]?.id,
      asset_id: null,
      amount: 0,
      fee: 0,
      currency: accounts.value[0]?.currency || "USD",
      channel: "other",
      pay_account_id: payAccounts.value[0]?.id || null,
      reference: "",
      paid_date: new Date().toISOString().slice(0, 10),
      notes: "",
      apply_renew: false,
      cycles: 1,
      files: [],
    };
  }
  vis.value = true;
}

function onKind() {
  if (form.value.kind === "recharge") form.value.asset_id = null;
  if (form.value.kind === "renewal") {
    form.value.account_id = null;
    form.value.apply_renew = false;
    form.value.cycles = form.value.cycles || 1;
  }
}

function onAccount() {
  const acc = pickedAccount.value;
  if (acc && form.value.kind === "recharge") form.value.currency = acc.currency;
  if (form.value.kind === "new_order" && form.value.asset_id) {
    const asset = assets.value.find((x) => x.id === form.value.asset_id);
    if (asset && asset.account_id !== form.value.account_id) form.value.asset_id = null;
  }
}

function onAsset() {
  const asset = assets.value.find((x) => x.id === form.value.asset_id);
  if (!asset) return;
  form.value.account_id = asset.account_id;
  form.value.currency = asset.currency;
  if (!form.value.amount) form.value.amount = Number(asset.price);
}

function onPick(ev) {
  pendingFiles.value = Array.from(ev.target.files || []);
  if (form.value.id) uploadNow();
}

async function uploadNow() {
  if (!form.value.id || !pendingFiles.value.length) return;
  await api.uploadPaymentFiles(form.value.id, pendingFiles.value);
  pendingFiles.value = [];
  form.value = await api.payment(form.value.id);
  ElMessage.success("凭证已上传");
  load();
}

async function save() {
  if (saving.value) return;
  if (form.value.kind === "recharge" && !form.value.account_id) {
    ElMessage.warning("余额充值请选择要充入的平台账户");
    return;
  }
  if (form.value.kind === "renewal" && !form.value.asset_id) {
    ElMessage.warning("续费请关联对应资产");
    return;
  }
  saving.value = true;
  try {
    const created = await api.createPayment({
      kind: form.value.kind,
      title: form.value.title,
      account_id: form.value.kind === "recharge" || form.value.kind === "new_order" || form.value.kind === "other" ? form.value.account_id : null,
      asset_id: form.value.kind === "recharge" ? null : form.value.asset_id,
      pay_account_id: form.value.pay_account_id || null,
      amount: form.value.amount,
      fee: form.value.fee || 0,
      currency: form.value.currency,
      channel: form.value.channel || "other",
      reference: form.value.reference,
      paid_date: form.value.paid_date,
      notes: form.value.notes,
      apply_renew: form.value.kind === "renewal" && !!form.value.apply_renew,
      cycles: form.value.kind === "renewal" ? Number(form.value.cycles || 1) : 1,
      create_bill: form.value.kind !== "recharge",
    });
    if (pendingFiles.value.length) {
      await api.uploadPaymentFiles(created.id, pendingFiles.value);
    }
    vis.value = false;
    ElMessage.success("已登记");
    load();
  } catch (e) {
    ElMessage.error(e.message || "登记失败");
  } finally {
    saving.value = false;
  }
}

async function saveMeta() {
  await api.updatePayment(form.value.id, {
    title: form.value.title,
    channel: form.value.channel || "other",
    pay_account_id: form.value.pay_account_id || null,
    reference: form.value.reference,
    notes: form.value.notes,
    fee: form.value.fee || 0,
  });
  if (pendingFiles.value.length) await uploadNow();
  ElMessage.success("已保存");
  load();
}

async function delFile(f) {
  await api.deletePaymentFile(form.value.id, f.id);
  form.value = await api.payment(form.value.id);
  load();
}

async function del(row) {
  await ElMessageBox.confirm("删除该缴费记录与凭证？不会回滚已入账的余额或费用发生。", "删除");
  await api.deletePayment(row.id);
  load();
}

usePageLoad(load);
</script>

<style scoped>
.receipts {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 10px;
}
.receipt {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 90px;
}
.pay-acc {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.pay-acc img {
  width: 22px;
  height: 22px;
  border-radius: 6px;
  object-fit: cover;
  border: 1px solid rgba(255, 255, 255, 0.15);
}
</style>
