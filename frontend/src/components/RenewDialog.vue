<template>
  <el-dialog v-model="visible" :title="dialogTitle" width="560px" @closed="reset">
    <div v-if="asset" class="muted" style="margin-bottom: 12px">
      {{ asset.nickname }} · {{ asset.provider_name }} / {{ asset.account_name }} · 到期
      {{ asset.next_renewal }} · {{ asset.currency }} {{ asset.price }} /
      {{ asset.billing_cycle_label || cycleName(asset.billing_cycle) }}
      · 带宽 {{ asset.bandwidth || "—" }} · 流量 {{ asset.traffic_quota || "—" }}
    </div>
    <el-radio-group v-model="form.mode" style="margin-bottom: 14px" @change="onMode">
      <el-radio-button value="renew">周期续费</el-radio-button>
      <el-radio-button value="plan_change">升级 / 降级</el-radio-button>
      <el-radio-button value="traffic_pack">购买流量包</el-radio-button>
    </el-radio-group>
    <el-form label-width="108px">
      <template v-if="form.mode === 'traffic_pack'">
        <el-form-item label="流量包">
          <el-input v-model="form.traffic_size" placeholder="如 1TB" />
          <p class="muted" style="margin: 6px 0 0; font-size: 12px; line-height: 1.5">
            套餐流量用完后另购。只记这笔费用，不改套餐价格、带宽流量和到期日。
          </p>
        </el-form-item>
        <el-form-item label="本次扣费">
          <el-input-number v-model="form.amount" :min="0" :precision="2" :step="1" />
        </el-form-item>
      </template>
      <template v-else-if="form.mode === 'renew'">
        <el-form-item label="期数">
          <el-input-number v-model="form.cycles" :min="1" :max="24" />
        </el-form-item>
        <el-form-item label="金额">
          <el-input-number v-model="form.amount" :min="0" :precision="2" :step="1" />
        </el-form-item>
      </template>
      <template v-else>
        <el-form-item label="本次扣费">
          <el-input-number v-model="form.amount" :min="0" :precision="2" :step="1" />
          <p class="muted" style="margin: 6px 0 0; font-size: 12px; line-height: 1.5">
            填写平台订单上的补差金额。程序不按剩余天数折算，避免和平台算法不一致。到期日保持不变。
          </p>
        </el-form-item>
        <el-form-item label="新套餐价格">
          <el-input-number v-model="form.new_price" :min="0" :precision="2" :step="1" />
          <p class="muted" style="margin: 6px 0 0; font-size: 12px; line-height: 1.5">
            之后每个周期按这个价格计费（当前为{{ asset ? cycleName(asset.billing_cycle) : "月缴" }}），例如从 15 调到 20。
          </p>
        </el-form-item>
        <el-form-item label="套餐名称">
          <el-input v-model="form.plan_name" placeholder="可改为新套餐名称，清空则保持不变" />
        </el-form-item>
        <el-form-item label="网络带宽">
          <el-input v-model="form.bandwidth" placeholder="如 200Mbps，清空则保持不变" />
        </el-form-item>
        <el-form-item label="带宽流量">
          <el-input v-model="form.traffic_quota" placeholder="如 2TB，清空则保持不变" />
        </el-form-item>
      </template>
      <el-form-item label="付款方式">
        <el-select v-model="form.pay_method">
          <el-option label="账户余额" value="balance" />
          <el-option label="外部支付" value="external" />
        </el-select>
      </el-form-item>
      <el-form-item v-if="form.pay_method === 'external'" label="缴费记录">
        <el-switch v-model="form.record_payment" />
        <span class="muted" style="margin-left: 10px; font-size: 12px; line-height: 1.5">
          打开后把这笔外部付款记入缴费记录。到期日只按本次操作计算一次，不会再多加一个周期。
        </span>
      </el-form-item>
      <el-form-item label="备注">
        <el-input v-model="form.notes" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="loading" @click="submit(false)">
        {{ confirmText }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { api } from "../api";
import { cycleName } from "../labels";

const emit = defineEmits(["done"]);
const visible = ref(false);
const loading = ref(false);
const asset = ref(null);
const form = reactive({
  mode: "renew",
  cycles: 1,
  amount: 0,
  new_price: 0,
  plan_name: "",
  bandwidth: "",
  traffic_quota: "",
  traffic_size: "",
  pay_method: "external",
  record_payment: false,
  notes: "",
});

const dialogTitle = computed(() => {
  if (form.mode === "plan_change") return "升级 / 降级";
  if (form.mode === "traffic_pack") return "购买流量包";
  return "续费";
});

const confirmText = computed(() => {
  if (form.mode === "plan_change") return "确认调整";
  if (form.mode === "traffic_pack") return "确认购买";
  return "确认续费";
});

watch(
  () => form.cycles,
  (n) => {
    if (form.mode === "renew" && asset.value) form.amount = Number(asset.value.price) * n;
  }
);

function open(row) {
  asset.value = row;
  form.mode = "renew";
  form.cycles = 1;
  form.amount = Number(row.price);
  form.new_price = Number(row.price);
  form.plan_name = row.plan_name || "";
  form.bandwidth = row.bandwidth || "";
  form.traffic_quota = row.traffic_quota || "";
  form.traffic_size = "";
  form.pay_method = row.pay_method || "external";
  form.record_payment = false;
  form.notes = "";
  visible.value = true;
}

function onMode(mode) {
  if (!asset.value) return;
  if (mode === "plan_change") {
    form.amount = 0;
    form.new_price = Number(asset.value.price);
    form.plan_name = asset.value.plan_name || "";
    form.bandwidth = asset.value.bandwidth || "";
    form.traffic_quota = asset.value.traffic_quota || "";
  } else if (mode === "traffic_pack") {
    form.amount = 0;
    form.traffic_size = "";
  } else {
    form.cycles = 1;
    form.amount = Number(asset.value.price);
  }
}

function reset() {
  asset.value = null;
}

async function submit(confirm) {
  if (!asset.value) return;
  if (form.mode === "plan_change") {
    if (form.amount == null || Number(form.amount) < 0) {
      ElMessage.warning("请填写本次扣费金额");
      return;
    }
    if (form.new_price == null || Number(form.new_price) < 0) {
      ElMessage.warning("请填写新的套餐价格");
      return;
    }
  }
  if (form.mode === "traffic_pack") {
    if (!String(form.traffic_size || "").trim()) {
      ElMessage.warning("请填写购买的流量");
      return;
    }
    if (form.amount == null || Number(form.amount) < 0) {
      ElMessage.warning("请填写本次扣费金额");
      return;
    }
  }
  loading.value = true;
  try {
    let body;
    if (form.mode === "plan_change") {
      body = {
        mode: "plan_change",
        amount: form.amount,
        new_price: form.new_price,
        ...(String(form.plan_name || "").trim() ? { plan_name: String(form.plan_name).trim() } : {}),
        ...(String(form.bandwidth || "").trim() ? { bandwidth: String(form.bandwidth).trim() } : {}),
        ...(String(form.traffic_quota || "").trim() ? { traffic_quota: String(form.traffic_quota).trim() } : {}),
        pay_method: form.pay_method,
        record_payment: form.pay_method === "external" && !!form.record_payment,
        notes: form.notes,
        confirm,
      };
    } else if (form.mode === "traffic_pack") {
      body = {
        mode: "traffic_pack",
        amount: form.amount,
        traffic_size: String(form.traffic_size).trim(),
        pay_method: form.pay_method,
        record_payment: form.pay_method === "external" && !!form.record_payment,
        notes: form.notes,
        confirm,
      };
    } else {
      body = {
        mode: "renew",
        cycles: form.cycles,
        amount: form.amount,
        pay_method: form.pay_method,
        record_payment: form.pay_method === "external" && !!form.record_payment,
        notes: form.notes,
        confirm,
      };
    }
    const result = await api.renew(asset.value.id, body);
    const done = { plan_change: "套餐已调整", traffic_pack: "流量包已入账", renew: "续费成功" };
    ElMessage.success(done[form.mode] || "续费成功");
    if (result?.notice_message) ElMessage.warning(result.notice_message);
    visible.value = false;
    emit("done");
  } catch (e) {
    const code = e.data?.detail?.code;
    if (code === "NEED_CONFIRM") {
      try {
        await ElMessageBox.confirm(e.data.detail.detail || e.message, "余额不足，确认继续？", {
          type: "warning",
          confirmButtonText: form.mode === "renew" ? "允许余额为负并续费" : "允许余额为负并扣费",
        });
        await submit(true);
      } catch {
        /* 取消 */
      }
    } else {
      ElMessage.error(typeof e.data?.detail === "string" ? e.data.detail : e.message);
    }
  } finally {
    loading.value = false;
  }
}

defineExpose({ open });
</script>
