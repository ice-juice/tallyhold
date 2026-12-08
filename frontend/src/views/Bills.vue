<template>
  <div class="page-fill">
    <div class="page-head">
      <h2>出账报表</h2>
      <el-space wrap>
        <el-date-picker v-model="month" type="month" value-format="YYYY-MM" @change="load" />
        <el-button type="primary" :loading="exporting" @click="exp">
          <el-icon style="margin-right: 4px"><Download /></el-icon>
          导出当前报表 Excel
        </el-button>
      </el-space>
    </div>
    <p class="muted" style="margin-top: -10px; margin-bottom: 18px; font-size: 13px">
      多维度出账口径：<b>实付交易</b>（当月真实资金流出与凭证）、<b>资产月费</b>（按周期平摊至当月成本）、<b>合并对照</b>（差额对账分析）。
    </p>

    <el-tabs v-model="tab" class="tabs-fill" @tab-change="load">
      <!-- 1. 实付交易 -->
      <el-tab-pane label="实付交易" name="cash">
        <div class="cards">
          <div class="stat">
            <div class="label">
              <span>本月真实实付</span>
              <el-icon style="color: #60a5fa"><Money /></el-icon>
            </div>
            <div class="value" style="color: #60a5fa">{{ cash.base_currency }} {{ cash.total_base }}</div>
          </div>
        </div>
        <p class="muted" style="margin: -6px 0 14px; font-size: 12px">
          手续费在明细里单独成行，按手续费币种汇率计入本月实付和分类汇总，不改变平台账户余额。
        </p>
        <div class="panel">
          <h3 style="margin-bottom: 12px">分类汇总</h3>
          <el-table :data="cash.by_kind || []" size="small" max-height="180">
            <el-table-column prop="kind" label="缴费分类">
              <template #default="{ row }">
                <el-tag size="small">{{ kindLabel[row.kind] || row.kind }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="amount_base" label="本位币合计">
              <template #default="{ row }">
                <span style="font-weight: 600; color: #1d2433">{{ row.amount_base }}</span>
              </template>
            </el-table-column>
          </el-table>
        </div>
        <div class="panel fill-table">
          <h3 style="margin-bottom: 12px">交易记录清单</h3>
          <TableFill :data="cash.items || []" size="small" scrollbar-always-on>
            <el-table-column prop="paid_date" label="支付日期" width="110" />
            <el-table-column label="分类" width="110">
              <template #default="{ row }">
                <el-tag size="small">{{ kindLabel[row.kind] || row.kind }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="title" label="标题说明" min-width="140" />
            <el-table-column label="平台 / 账户" min-width="170">
              <template #default="{ row }">{{ row.provider_name }} / {{ row.account_name }}</template>
            </el-table-column>
            <el-table-column prop="asset_nickname" label="关联资产" min-width="120" />
            <el-table-column label="金额折算" width="180">
              <template #default="{ row }">
                <span style="font-weight: 600; color: #1d2433">{{ row.currency }} {{ row.amount }}</span>
                <span style="color: #8b93a7; font-size: 11px"> → {{ row.amount_base }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="file_count" label="凭证数" width="80" />
          </TableFill>
        </div>
      </el-tab-pane>

      <!-- 2. 资产月费平摊 -->
      <el-tab-pane label="资产月费" name="accrual">
        <div class="cards">
          <div class="stat">
            <div class="label">
              <span>本月资产应计平摊</span>
              <el-icon style="color: #a78bfa"><TrendCharts /></el-icon>
            </div>
            <div class="value" style="color: #a78bfa">{{ accrual.base_currency }} {{ accrual.total_base }}</div>
          </div>
        </div>
        <div class="panel">
          <h3 style="margin-bottom: 12px">按平台/账户小计</h3>
          <el-table :data="accrual.by_account || []" size="small" max-height="180">
            <el-table-column prop="provider_name" label="平台" />
            <el-table-column prop="account_name" label="账户" />
            <el-table-column prop="amount_base" label="本位币小计">
              <template #default="{ row }">
                <span style="font-weight: 600; color: #1d2433">{{ row.amount_base }}</span>
              </template>
            </el-table-column>
          </el-table>
        </div>
        <div class="panel fill-table">
          <h3 style="margin-bottom: 12px">各资产月度折算明细</h3>
          <TableFill :data="accrual.items || []" size="small" scrollbar-always-on>
            <el-table-column prop="provider_name" label="平台" />
            <el-table-column prop="account_name" label="账户" />
            <el-table-column prop="nickname" label="资产" min-width="130" />
            <el-table-column prop="type" label="类型" width="110" />
            <el-table-column label="原周期价" width="150">
              <template #default="{ row }">{{ row.currency }} {{ row.price }} / {{ row.billing_cycle_label || cycleName(row.billing_cycle) }}</template>
            </el-table-column>
            <el-table-column prop="monthly_cost" label="原币月费" width="120" />
            <el-table-column prop="monthly_cost_base" label="折合本位币" width="130">
              <template #default="{ row }">
                <span style="font-weight: 600; color: #34d399">{{ row.monthly_cost_base }}</span>
              </template>
            </el-table-column>
          </TableFill>
        </div>
      </el-tab-pane>

      <!-- 3. 合并对照 -->
      <el-tab-pane label="合并对照" name="reconcile">
        <div class="cards">
          <div class="stat">
            <div class="label">实付总额</div>
            <div class="value" style="color: #60a5fa">{{ rec.cash_total }}</div>
          </div>
          <div class="stat">
            <div class="label">资产月费总额</div>
            <div class="value" style="color: #a78bfa">{{ rec.accrual_total }}</div>
          </div>
          <div class="stat">
            <div class="label">差额（实付 − 月费）</div>
            <div class="value" :class="Number(rec.difference) < 0 ? 'danger' : 'ok'">{{ rec.difference }}</div>
          </div>
        </div>
        <div class="panel fill-table">
          <p class="muted" style="font-size: 13px; margin-bottom: 14px">
            差额为正：当月发生预充值或一次性大额支出；为负：当月在消化历史余额或存在尚未补缴。
          </p>
          <TableFill :data="rec.by_account || []" size="small" scrollbar-always-on>
            <el-table-column prop="provider_name" label="平台" />
            <el-table-column prop="account_name" label="账户" />
            <el-table-column prop="cash_base" label="实付总计" />
            <el-table-column prop="accrual_base" label="月费总计" />
            <el-table-column label="当月差额">
              <template #default="{ row }">
                <span :style="{ color: Number(row.difference) < 0 ? '#fb7185' : '#34d399', fontWeight: '600' }">
                  {{ row.difference }}
                </span>
              </template>
            </el-table-column>
          </TableFill>
        </div>
      </el-tab-pane>

      <!-- 4. 费用发生 -->
      <el-tab-pane label="费用发生" name="occurred">
        <div class="panel">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px">
            <p class="muted" style="margin: 0; font-size: 13px">
              本月费用总计：<b style="color: #34d399; font-size: 18px">{{ occurred.total_base }}</b>
            </p>
            <el-button type="primary" size="small" @click="openManual">
              <el-icon style="margin-right: 4px"><Plus /></el-icon>
              手工记账
            </el-button>
          </div>

          <h3 style="margin-bottom: 10px">按账户汇总</h3>
          <el-table :data="occurred.summary || []" size="small" max-height="180">
            <el-table-column prop="provider_name" label="平台" />
            <el-table-column prop="account_name" label="账户" />
            <el-table-column prop="amount_base" label="小计（本位币）" />
          </el-table>
        </div>
        <div class="panel fill-table">
          <h3 style="margin-bottom: 10px">明细列表</h3>
          <TableFill :data="occurred.items || []" size="small" scrollbar-always-on>
            <el-table-column prop="date" label="发生日期" width="120" />
            <el-table-column prop="provider_name" label="平台" />
            <el-table-column prop="account_name" label="账户" />
            <el-table-column prop="asset_nickname" label="资产" />
            <el-table-column prop="category" label="类别" width="100">
              <template #default="{ row }">
                <el-tag size="small">{{ billCategoryLabel[row.category] || row.category }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="金额" width="160">
              <template #default="{ row }">{{ row.currency }} {{ row.amount }} → {{ row.amount_base }}</template>
            </el-table-column>
            <el-table-column prop="pay_method" label="付款通道" width="100" />
            <el-table-column prop="notes" label="备注" />
            <el-table-column width="80">
              <template #default="{ row }">
                <el-button link type="danger" @click="delBill(row)">删除</el-button>
              </template>
            </el-table-column>
          </TableFill>
        </div>
      </el-tab-pane>
    </el-tabs>

    <!-- 手工记账弹窗 -->
    <el-dialog v-model="vis" title="手工记账" width="500px">
      <el-form label-width="100px">
        <el-form-item label="平台账户">
          <el-select v-model="form.account_id" style="width: 100%">
            <el-option v-for="a in accounts" :key="a.id" :label="`${a.provider_name} / ${a.name}`" :value="a.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="关联资产">
          <el-select v-model="form.asset_id" clearable placeholder="可选" style="width: 100%">
            <el-option v-for="x in assets" :key="x.id" :label="x.nickname" :value="x.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="费用类别">
          <el-select v-model="form.category" style="width: 100%">
            <el-option label="续费" value="renewal" />
            <el-option label="升级/降级" value="plan_change" />
            <el-option label="流量包" value="traffic_pack" />
            <el-option label="新购" value="new_order" />
            <el-option label="附加费" value="surcharge" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="发生金额"><el-input-number v-model="form.amount" :precision="2" :min="0" style="width: 100%" /></el-form-item>
        <el-form-item label="币种"><el-input v-model="form.currency" /></el-form-item>
        <el-form-item label="支付方式">
          <el-select v-model="form.pay_method" style="width: 100%">
            <el-option label="账户余额" value="balance" />
            <el-option label="外部付款" value="external" />
          </el-select>
        </el-form-item>
        <el-form-item label="记账日期"><el-date-picker v-model="form.date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
        <el-form-item label="备注说明"><el-input v-model="form.notes" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="vis = false">取消</el-button>
        <el-button type="primary" @click="saveBill">保存记账</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { api, download } from "../api";
import { billCategoryLabel, cycleName, kindLabel } from "../labels";
import TableFill from "../components/TableFill.vue";
import { usePageLoad } from "../usePageLoad";

const now = new Date();
const month = ref(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`);
const tab = ref("cash");
const cash = ref({ items: [], by_kind: [], total_base: 0 });
const accrual = ref({ items: [], by_account: [], total_base: 0 });
const rec = ref({ by_account: [], cash_total: 0, accrual_total: 0, difference: 0 });
const occurred = ref({ items: [], summary: [], total_base: 0 });
const accounts = ref([]);
const assets = ref([]);
const vis = ref(false);
const form = ref({});
const exporting = ref(false);

function ym() {
  const [y, m] = month.value.split("-").map(Number);
  return { y, m };
}

async function load() {
  const { y, m } = ym();
  accounts.value = await api.accounts();
  assets.value = await api.assets({ status: "" });
  if (tab.value === "cash") cash.value = await api.reportCash(y, m);
  if (tab.value === "accrual") accrual.value = await api.reportAccrual(y, m);
  if (tab.value === "reconcile") rec.value = await api.reportReconcile(y, m);
  if (tab.value === "occurred") occurred.value = await api.bills(y, m);
}

async function exp() {
  if (!month.value) {
    ElMessage.warning("请先选择月份");
    return;
  }
  const { y, m } = ym();
  const map = {
    cash: [`/api/excel/export/cash?year=${y}&month=${m}`, `cash-${month.value}.xlsx`],
    accrual: [`/api/excel/export/accrual?year=${y}&month=${m}`, `accrual-${month.value}.xlsx`],
    reconcile: [`/api/excel/export/reconcile?year=${y}&month=${m}`, `reconcile-${month.value}.xlsx`],
    occurred: [`/api/excel/export/bills?year=${y}&month=${m}`, `bills-${month.value}.xlsx`],
  };
  const pair = map[tab.value];
  if (!pair) {
    ElMessage.error("当前报表暂不能导出");
    return;
  }
  const [url, name] = pair;
  exporting.value = true;
  try {
    await download(url, name);
    ElMessage.success("已开始下载");
  } catch (err) {
    ElMessage.error(err?.message || "导出失败");
  } finally {
    exporting.value = false;
  }
}

function openManual() {
  form.value = {
    account_id: accounts.value[0]?.id,
    asset_id: null,
    category: "other",
    amount: 0,
    currency: "USD",
    pay_method: "external",
    date: new Date().toISOString().slice(0, 10),
    notes: "",
  };
  vis.value = true;
}

async function saveBill() {
  await api.createBill(form.value);
  vis.value = false;
  ElMessage.success("已记账");
  load();
}

async function delBill(row) {
  await ElMessageBox.confirm("删除该费用发生？不影响已发生的流水。", "删除");
  await api.deleteBill(row.id);
  load();
}

usePageLoad(load);
</script>
