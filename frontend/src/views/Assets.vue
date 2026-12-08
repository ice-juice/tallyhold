<template>
  <div class="page-fill">
    <div class="page-head">
      <h2>资产管理</h2>
      <el-space wrap>
        <el-button @click="saveExcel('/api/excel/template', 'template.xlsx')">
          <el-icon style="margin-right: 4px"><Download /></el-icon>
          导入模板
        </el-button>
        <el-upload :auto-upload="false" :show-file-list="false" accept=".xlsx" :on-change="onFile">
          <el-button>
            <el-icon style="margin-right: 4px"><Upload /></el-icon>
            导入预览
          </el-button>
        </el-upload>
        <el-button @click="saveExcel('/api/excel/export/assets', 'assets.xlsx')">
          <el-icon style="margin-right: 4px"><Document /></el-icon>
          导出清单
        </el-button>
        <el-button :loading="resending" @click="resendRenewal">
          <el-icon style="margin-right: 4px"><Bell /></el-icon>
          补发续费通知
        </el-button>
        <el-button type="primary" @click="openEdit()">
          <el-icon style="margin-right: 4px"><Plus /></el-icon>
          新增资产
        </el-button>
      </el-space>
    </div>

    <!-- 筛选面板 -->
    <div class="panel">
      <el-space wrap :size="12">
        <el-input
          v-model="query.q"
          placeholder="搜索昵称 / 服务号 / IP / 主机"
          clearable
          style="width: 260px"
          @change="load"
        >
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-select v-model="query.provider_id" placeholder="所属平台" clearable style="width: 150px" @change="load">
          <el-option v-for="p in providers" :key="p.id" :label="p.name" :value="p.id" />
        </el-select>
        <el-select v-model="query.account_id" placeholder="所属账户" clearable style="width: 160px" @change="load">
          <el-option v-for="a in accounts" :key="a.id" :label="`${a.provider_name} / ${a.name}`" :value="a.id" />
        </el-select>
        <el-select v-model="query.type" placeholder="硬件类型" clearable style="width: 130px" @change="load">
          <el-option label="独立服务器" value="dedicated" />
          <el-option label="VPS" value="vps" />
          <el-option label="其他" value="other" />
        </el-select>
        <el-select v-model="query.status" placeholder="运行状态" clearable style="width: 120px" @change="load">
          <el-option label="在役" value="active" />
          <el-option label="过期" value="expired" />
          <el-option label="已归档" value="archived" />
        </el-select>
      </el-space>
    </div>

    <!-- 资产表格面板 -->
    <div class="panel fill-table asset-copy" @mousedown="onCellPointerDown">
      <TableFill :data="rows" size="small" scrollbar-always-on @cell-click="onCellClick">
        <el-table-column prop="nickname" label="资产昵称" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <span style="font-weight: 600; color: #1d2433">{{ row.nickname }}</span>
          </template>
        </el-table-column>
        <el-table-column label="平台 / 账户" min-width="160">
          <template #default="{ row }">{{ row.provider_name }} / {{ row.account_name }}</template>
        </el-table-column>
        <el-table-column prop="service_id" label="服务号" width="110" />
        <el-table-column prop="bandwidth" label="网络带宽" width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ row.bandwidth || "—" }}</template>
        </el-table-column>
        <el-table-column prop="traffic_quota" label="带宽流量" width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ row.traffic_quota || "—" }}</template>
        </el-table-column>
        <el-table-column prop="ip" label="IP 地址" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <span style="font-family: monospace; color: #6d5efc">{{ row.ip || "—" }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="next_renewal" label="下次到期" width="110" />
        <el-table-column label="剩余天数" width="108">
          <template #default="{ row }">
            <span :class="dayClass(row.days_left, row.remind_days)">{{ row.days_left }} 天</span>
          </template>
        </el-table-column>
        <el-table-column label="价格周期" width="160">
          <template #default="{ row }">
            <span style="font-weight: 600; color: #4b5568">{{ row.currency }} {{ row.price }} / {{ row.billing_cycle_label || cycleName(row.billing_cycle) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="月均折合" width="100">
          <template #default="{ row }">
            <span style="color: #8b93a7">{{ row.monthly_cost }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="80">
          <template #default="{ row }">
            <el-tag
              size="small"
              :type="row.status === 'active' ? 'success' : row.status === 'expired' ? 'danger' : 'info'"
            >
              {{ row.status === 'active' ? '在役' : row.status === 'expired' ? '过期' : '已归档' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="248" class-name="col-ops">
          <template #default="{ row }">
            <el-button link type="primary" @click="renew.open(row)">续费</el-button>
            <el-button link @click="openEdit(row)">编辑</el-button>
            <el-button link @click="doTransfer(row)">转移</el-button>
            <el-button link @click="doArchive(row)">归档</el-button>
            <el-button link type="danger" @click="doDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </TableFill>
    </div>

    <!-- 新增 / 编辑资产弹窗 -->
    <el-dialog
      v-model="editVis"
      :title="form.id ? '编辑资产' : '新增资产'"
      width="740px"
      :close-on-click-modal="!saving"
      :close-on-press-escape="!saving"
      :show-close="!saving"
    >
      <el-form label-width="100px">
        <el-row :gutter="14">
          <el-col :span="12">
            <el-form-item label="所属账户">
              <el-select v-model="form.account_id" filterable style="width: 100%">
                <el-option v-for="a in accounts" :key="a.id" :label="`${a.provider_name} / ${a.name}`" :value="a.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="设备类型">
              <el-select v-model="form.type" style="width: 100%">
                <el-option label="独立服务器" value="dedicated" />
                <el-option label="VPS" value="vps" />
                <el-option label="其他" value="other" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12"><el-form-item label="资产昵称"><el-input v-model="form.nickname" placeholder="方便识别的备注名" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="服务编号"><el-input v-model="form.service_id" placeholder="平台账单/服务 ID" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="产品名"><el-input v-model="form.product_name" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="套餐"><el-input v-model="form.plan_name" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="地区机房"><el-input v-model="form.region" placeholder="如 洛杉矶、东京" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="主机名"><el-input v-model="form.hostname" /></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="IP 地址"><el-input v-model="form.ip" type="textarea" :rows="2" placeholder="支持多 IP，逗号或换行" /></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="硬件配置"><el-input v-model="form.spec" placeholder="如 2C 2G 40G SSD" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="网络带宽"><el-input v-model="form.bandwidth" placeholder="如 100Mbps" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="带宽流量"><el-input v-model="form.traffic_quota" placeholder="如 1TB / 月" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="周期价格"><el-input-number v-model="form.price" :precision="2" style="width: 100%" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="结算币种"><el-input v-model="form.currency" /></el-form-item></el-col>
          <el-col :span="12">
            <el-form-item label="缴费周期">
              <el-select v-model="form.billing_cycle" style="width: 100%" @change="onCycleChange">
                <el-option v-for="opt in billingCycleOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="计费起始日">
              <el-date-picker v-model="form.billing_start" value-format="YYYY-MM-DD" style="width: 100%" @change="onStartChange" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="到期时间">
              <el-date-picker v-model="form.next_renewal" value-format="YYYY-MM-DD" style="width: 100%" @change="dueManual = true" />
              <div class="muted" style="font-size: 12px; line-height: 1.4; margin-top: 4px">
                默认按计费起始日 + 一个{{ cycleName(form.billing_cycle) }}周期自动计算；续费后系统顺延。可手工纠偏。
              </div>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="续费策略">
              <el-select v-model="form.renew_policy" style="width: 100%">
                <el-option label="手动续费" value="manual" />
                <el-option label="余额自动续费" value="auto" />
                <el-option label="到期不续费" value="stop" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="付款方式">
              <el-select v-model="form.pay_method" style="width: 100%">
                <el-option label="账户余额" value="balance" />
                <el-option label="外部支付" value="external" />
              </el-select>
              <div v-if="!form.id" class="muted" style="font-size: 12px; line-height: 1.4; margin-top: 4px">
                以后续费默认用这种方式。这次保存扣不扣余额，由下面的选项决定。
              </div>
            </el-form-item>
          </el-col>
          <el-col v-if="!form.id" :span="24">
            <el-form-item label="本次扣款">
              <el-radio-group v-model="form.balance_action">
                <el-radio value="none">仅补录，不扣余额</el-radio>
                <el-radio value="deduct">从账户余额扣除</el-radio>
              </el-radio-group>
              <div class="muted" style="font-size: 12px; line-height: 1.5; margin-top: 6px">
                <template v-if="form.balance_action === 'deduct'">
                  按周期价格从所属账户扣款，并记一笔购买新增。余额不足时会再确认是否允许扣成负数。价格为 0 时不扣款。
                  <div v-if="deductPreview" style="margin-top: 4px">
                    当前余额 <b>{{ deductPreview.currency }} {{ deductPreview.balance }}</b>
                    <template v-if="deductPreview.sameCurrency">
                      ，本次扣除 <b>{{ deductPreview.assetCurrency }} {{ deductPreview.price }}</b>
                      <span v-if="deductPreview.zero">（价格为 0，不会扣款）</span>
                      <span v-else-if="deductPreview.short" class="warn">（余额不足，保存时会再确认）</span>
                    </template>
                    <template v-else>
                      ，资产价格为 {{ deductPreview.assetCurrency }} {{ deductPreview.price }}，将按汇率折成账户币种后扣除。
                    </template>
                  </div>
                </template>
                <template v-else>只写入这条资产，不记账、不改账户余额。适合补填已经在用的机器。</template>
              </div>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="运行状态">
              <el-select v-model="form.status" style="width: 100%">
                <el-option label="在役" value="active" />
                <el-option label="过期" value="expired" />
                <el-option label="已归档" value="archived" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="提前提醒天数">
              <el-input-number v-model="form.remind_days" :min="0" style="width: 100%" />
              <span class="muted" style="margin-left: 8px; font-size: 12px">空则用全局（默认 7 天），进入后每天通知</span>
            </el-form-item>
          </el-col>
          <el-col :span="24"><el-form-item label="备注"><el-input v-model="form.notes" type="textarea" :rows="2" /></el-form-item></el-col>
        </el-row>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="editVis = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="saving" @click="save(false)">
          {{ saveLabel }}
        </el-button>
      </template>
    </el-dialog>

    <!-- Excel 导入预览弹窗 -->
    <el-dialog v-model="impVis" title="Excel 导入预览" width="840px">
      <p v-if="preview.errors?.length" class="warn">{{ preview.errors.join("；") }}</p>
      <p style="font-weight: 600; color: #4b5568; margin-bottom: 6px">识别出的账户行：</p>
      <el-table :data="preview.accounts || []" size="small" max-height="180">
        <el-table-column prop="row" label="行" width="60" />
        <el-table-column prop="provider" label="平台" />
        <el-table-column prop="account" label="账户" />
        <el-table-column prop="action" label="动作" width="90" />
        <el-table-column label="错误校验">
          <template #default="{ row }">{{ (row.errors || []).join("；") }}</template>
        </el-table-column>
      </el-table>
      <p style="font-weight: 600; color: #4b5568; margin: 14px 0 6px">识别出的资产行：</p>
      <el-table :data="preview.assets || []" size="small" max-height="220">
        <el-table-column prop="row" label="行" width="60" />
        <el-table-column prop="nickname" label="昵称" />
        <el-table-column prop="service_id" label="服务号" />
        <el-table-column prop="action" label="动作" width="90" />
        <el-table-column label="错误校验">
          <template #default="{ row }">{{ (row.errors || []).join("；") }}</template>
        </el-table-column>
      </el-table>
      <div style="margin-top: 14px">
        <el-form-item label="同服务编号策略">
          <el-radio-group v-model="impMode">
            <el-radio value="skip">跳过已存在</el-radio>
            <el-radio value="update">覆盖更新已存在</el-radio>
          </el-radio-group>
        </el-form-item>
      </div>
      <template #footer>
        <el-button @click="impVis = false">取消</el-button>
        <el-button type="primary" :disabled="!preview.ok" @click="doImport">确认写入</el-button>
      </template>
    </el-dialog>
    <RenewDialog ref="renew" @done="load" />
  </div>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { api, download } from "../api";
import { addBillingCyclesISO, billingCycleOptions, cycleName } from "../labels";
import RenewDialog from "../components/RenewDialog.vue";
import TableFill from "../components/TableFill.vue";
import { usePageLoad } from "../usePageLoad";

const route = useRoute();

const rows = ref([]);
const providers = ref([]);
const accounts = ref([]);
const query = ref({ q: "", provider_id: "", account_id: "", type: "", status: "active" });
const editVis = ref(false);
const form = ref({});
const renew = ref();
const impVis = ref(false);
const preview = ref({});
const impMode = ref("skip");
const pendingFile = ref(null);
const dueManual = ref(false);
const resending = ref(false);
const saving = ref(false);

function todayISO() {
  return new Date().toISOString().slice(0, 10);
}

function emptyForm() {
  const start = todayISO();
  return {
    account_id: accounts.value[0]?.id,
    type: "vps",
    nickname: "",
    service_id: "",
    product_name: "",
    plan_name: "",
    region: "",
    ip: "",
    hostname: "",
    spec: "",
    bandwidth: "",
    traffic_quota: "",
    price: 0,
    currency: "USD",
    billing_cycle: "monthly",
    cycle_months: 1,
    billing_start: start,
    next_renewal: addBillingCyclesISO(start, "monthly"),
    renew_policy: "manual",
    pay_method: "external",
    balance_action: "none",
    remind_days: null,
    status: "active",
    notes: "",
  };
}

function refreshDue() {
  if (dueManual.value || !form.value.billing_start || !form.value.billing_cycle) return;
  form.value.next_renewal = addBillingCyclesISO(form.value.billing_start, form.value.billing_cycle);
}

function onCycleChange() {
  if (!form.value.id) dueManual.value = false;
  refreshDue();
}

function onStartChange() {
  if (!form.value.id) dueManual.value = false;
  refreshDue();
}

let cellPointer = null;

function onCellPointerDown(event) {
  cellPointer = { x: event.clientX, y: event.clientY };
}

function onCellClick(row, column, cell, event) {
  if (!cell || column?.label === "操作") return;
  if (event?.target?.closest?.("button, a, .el-button")) return;
  const moved = cellPointer
    && Math.abs(event.clientX - cellPointer.x) + Math.abs(event.clientY - cellPointer.y) > 4;
  if (moved) return;
  const range = document.createRange();
  range.selectNodeContents(cell);
  const selection = window.getSelection();
  if (!selection) return;
  selection.removeAllRanges();
  selection.addRange(range);
}

function dayClass(n, remind) {
  const r = remind ?? 7;
  if (n < 0 || n <= 3) return "danger";
  if (n <= r) return "warn";
  return "ok";
}

async function resendRenewal() {
  try {
    await ElMessageBox.confirm(
      "会向已启用渠道重发提醒，只包含当前筛选里已进入提醒窗口的在役资产。今天发过也会再发。",
      "补发续费通知",
      { confirmButtonText: "补发", cancelButtonText: "取消", type: "warning" }
    );
  } catch {
    return;
  }
  resending.value = true;
  try {
    const result = await api.resendRenewalNotice(query.value);
    const sent = Number(result?.sent || 0);
    const failed = Number(result?.failed || 0);
    const text = result?.message || `已补发 ${sent} 条，失败 ${failed} 条`;
    if (result?.reason === "none") {
      ElMessage.info(text || "没有需要补发的资产");
    } else if (result?.ok && failed === 0 && !String(text).includes("部分渠道失败")) {
      ElMessage.success(text);
    } else {
      ElMessage.warning(text);
    }
  } catch (err) {
    ElMessage.error(err.message || "补发失败");
  } finally {
    resending.value = false;
  }
}

async function saveExcel(url, filename) {
  try {
    await download(url, filename);
  } catch (err) {
    ElMessage.error(err?.message || "下载失败");
  }
}

async function load() {
  providers.value = await api.providers();
  accounts.value = await api.accounts();
  rows.value = await api.assets(query.value);
}

const pickedAccount = computed(
  () => accounts.value.find((a) => a.id === form.value.account_id) || null
);

const deductPreview = computed(() => {
  if (form.value.id || form.value.balance_action !== "deduct" || !pickedAccount.value) return null;
  const account = pickedAccount.value;
  const price = Number(form.value.price || 0);
  const assetCurrency = (form.value.currency || "").trim() || account.currency;
  const sameCurrency = assetCurrency.toUpperCase() === String(account.currency || "").toUpperCase();
  return {
    currency: account.currency,
    balance: account.balance,
    assetCurrency,
    price: Number.isFinite(price) ? price.toFixed(2) : form.value.price,
    sameCurrency,
    short: sameCurrency && price > 0 && Number(account.balance) < price,
    zero: !(price > 0),
  };
});

const saveLabel = computed(() => {
  if (saving.value) return "保存中…";
  if (!form.value.id && form.value.balance_action === "deduct") return "保存并扣款";
  if (!form.value.id) return "保存，不扣余额";
  return "保存";
});

function purchaseText(created) {
  const action = created?.balance_action;
  if (action === "deducted") {
    return `已保存，已从余额扣除 ${created.debit_currency} ${created.debited_amount}，剩余 ${created.balance_after}`;
  }
  if (action === "skipped_zero") return "已保存，价格为 0，未扣除余额";
  if (action === "recorded") return "已保存，已记账，未扣除余额";
  if (action === "none") return "已保存资产，未扣除余额";
  return "已保存";
}

function openEdit(row) {
  dueManual.value = !!row;
  form.value = row ? { ...row } : emptyForm();
  if (!form.value.billing_cycle) form.value.billing_cycle = "monthly";
  if (!row) refreshDue();
  editVis.value = true;
}

async function save(confirm = false) {
  if (saving.value) return;
  const nickname = (form.value.nickname || "").trim();
  if (!nickname) {
    ElMessage.warning("请填写资产昵称");
    return;
  }
  if (!form.value.account_id) {
    ElMessage.warning("请选择所属账户");
    return;
  }
  saving.value = true;
  const editing = !!form.value.id;
  const body = { ...form.value };
  delete body.id;
  delete body.provider_name;
  delete body.account_name;
  delete body.days_left;
  delete body.monthly_cost;
  delete body.monthly_cost_base;
  delete body.last_renewal_error;
  delete body.billing_cycle_label;
  delete body.created_at;
  delete body.updated_at;
  delete body.provider_id;
  delete body.record_purchase;
  delete body.deduct_balance;
  delete body.balance_action;
  delete body.confirm;
  delete body.balance_after;
  delete body.debited_amount;
  delete body.debit_currency;
  const deduct = !editing && form.value.balance_action === "deduct";
  try {
    let created = null;
    if (editing) await api.updateAsset(form.value.id, body);
    else {
      created = await api.createAsset({
        ...body,
        nickname,
        record_purchase: deduct,
        deduct_balance: deduct,
        confirm: confirm === true,
      });
    }
    editVis.value = false;
    ElMessage.success(editing ? "已保存" : purchaseText(created));
    try {
      await load();
    } catch (err) {
      ElMessage.warning(err?.message || "已保存，但列表刷新失败");
    }
  } catch (e) {
    const code = e.data?.detail?.code;
    if (!editing && code === "NEED_CONFIRM") {
      try {
        await ElMessageBox.confirm(e.data.detail.detail || e.message, "余额不足，确认继续？", {
          type: "warning",
          confirmButtonText: "允许余额为负并购买",
          cancelButtonText: "取消",
        });
      } catch {
        return;
      }
      saving.value = false;
      await save(true);
      return;
    }
    const detail = e.data?.detail;
    ElMessage.error(typeof detail === "string" ? detail : e.message);
  } finally {
    saving.value = false;
  }
}

async function doTransfer(row) {
  const options = accounts.value.map((a) => `${a.id}:${a.provider_name}/${a.name}`).join("\n");
  const { value } = await ElMessageBox.prompt(`输入目标账户 ID：\n${options}`, "转账户");
  await api.transfer(row.id, { account_id: Number(value) });
  ElMessage.success("已转移");
  load();
}

async function doArchive(row) {
  await ElMessageBox.confirm("归档后不再计入统计，历史账单保留。", "归档");
  await api.archive(row.id);
  load();
}

async function doDelete(row) {
  await ElMessageBox.confirm("第一次确认：确定删除该资产？账单将保留但解除关联。", "删除");
  await ElMessageBox.confirm("第二次确认：此操作不可恢复。", "再次确认删除", { type: "warning" });
  await api.deleteAsset(row.id);
  ElMessage.success("已删除");
  load();
}

async function onFile(file) {
  pendingFile.value = file.raw;
  preview.value = await api.previewExcel(file.raw);
  impVis.value = true;
}

async function doImport() {
  const r = await api.importExcel(pendingFile.value, impMode.value);
  if (!r.ok) {
    ElMessage.error("导入被拒绝，请修正错误行");
    preview.value = r.preview || preview.value;
    return;
  }
  ElMessage.success(`导入完成：新增资产 ${r.created.assets}，更新 ${r.updated}，跳过 ${r.skipped}`);
  impVis.value = false;
  load();
}

function applyRouteQuery() {
  if (typeof route.query.q === "string") query.value.q = route.query.q;
}

usePageLoad(() => {
  applyRouteQuery();
  load();
});
watch(
  () => route.query.q,
  () => {
    applyRouteQuery();
    load();
  }
);
</script>

<style scoped>
.asset-copy :deep(.el-table__body .cell),
.asset-copy :deep(.el-table__body .cell *) {
  user-select: text;
  -webkit-user-select: text;
}

.asset-copy :deep(.col-ops .cell),
.asset-copy :deep(.col-ops .cell *) {
  user-select: none;
  -webkit-user-select: none;
}
</style>
