<template>
  <span class="charge-actions">
    <el-button size="small" type="primary" plain @click="openPaid">已扣费</el-button>
    <el-button size="small" :loading="busy === 'unpaid'" @click="mark('unpaid')">未扣费</el-button>
    <el-popconfirm title="跳过本期？本期不计入统计，也不再询问。" @confirm="mark('skipped')">
      <template #reference>
        <el-button size="small" :loading="busy === 'skipped'">跳过</el-button>
      </template>
    </el-popconfirm>

    <el-dialog v-model="visible" title="确认已扣费" width="420px" append-to-body>
      <div class="muted" style="margin-bottom: 12px">
        {{ charge.card_display_name }} · {{ charge.subscription_name || "手工补录" }} · 计划
        {{ charge.planned_date }}
      </div>
      <el-form label-width="90px">
        <el-form-item label="实际扣费日">
          <el-date-picker v-model="chargedDate" type="date" value-format="YYYY-MM-DD" style="width: 180px" />
        </el-form-item>
        <el-form-item label="实际金额">
          <el-input-number v-model="amount" :precision="2" :step="1" style="width: 180px" />
          <span class="muted" style="margin-left: 8px">{{ charge.currency }}</span>
        </el-form-item>
      </el-form>
      <p class="muted" style="margin: 0; font-size: 12px">确认后只记这笔扣费，不改动卡余额。</p>
      <template #footer>
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="busy === 'paid'" @click="confirmPaid">确认</el-button>
      </template>
    </el-dialog>
  </span>
</template>

<script setup>
import { ref } from "vue";
import { ElMessage } from "element-plus";
import { api } from "../api";
import { todayISO } from "../labels";

const props = defineProps({ charge: { type: Object, required: true } });
const emit = defineEmits(["done"]);

const visible = ref(false);
const busy = ref("");
const chargedDate = ref(todayISO());
const amount = ref(0);

function openPaid() {
  chargedDate.value = todayISO();
  amount.value = Number(props.charge.amount || 0);
  visible.value = true;
}

async function mark(result) {
  busy.value = result;
  try {
    await api.confirmCardCharge(props.charge.id, { result });
    ElMessage.success(result === "unpaid" ? "已记为未扣费" : "已跳过本期");
    emit("done");
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    busy.value = "";
  }
}

async function confirmPaid() {
  busy.value = "paid";
  try {
    await api.confirmCardCharge(props.charge.id, {
      result: "paid",
      charged_date: chargedDate.value,
      amount: Number(amount.value).toFixed(2),
    });
    ElMessage.success("已记为已扣费");
    visible.value = false;
    emit("done");
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    busy.value = "";
  }
}
</script>

<style scoped>
.charge-actions {
  display: inline-flex;
  gap: 6px;
  white-space: nowrap;
}
</style>
