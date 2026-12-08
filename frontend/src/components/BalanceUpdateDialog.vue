<template>
  <el-dialog v-model="visible" :title="target.kind === 'account' ? '更新账户余额' : '更新卡余额'" width="440px">
    <div v-if="target.label" class="muted" style="margin-bottom: 12px">
      {{ target.label }}
    </div>
    <el-form label-width="90px">
      <el-form-item label="当前余额">
        <el-input-number v-model="balance" :precision="2" :step="10" style="width: 180px" />
        <span class="muted" style="margin-left: 8px">{{ target.currency }}</span>
      </el-form-item>
    </el-form>
    <p class="muted" style="margin: 0; font-size: 12px; line-height: 1.6">
      <template v-if="target.kind === 'account'">
        这笔余额属于持卡账户。名下跟随账户的卡都用它判断够不够扣，不会记到某一张卡上。保存后覆盖旧值，不记流水。
      </template>
      <template v-else>
        直接填这张卡的最新余额，保存后覆盖旧值。这里不记流水，也不影响所属账户。
      </template>
    </p>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref } from "vue";
import { ElMessage } from "element-plus";
import { api } from "../api";

const emit = defineEmits(["saved"]);
const visible = ref(false);
const saving = ref(false);
const target = ref({ kind: "card", id: null, label: "", currency: "USD" });
const balance = ref(0);

function open(row) {
  target.value = {
    kind: "card",
    id: row.id,
    label: row.display_name,
    currency: row.balance_currency || row.currency,
  };
  balance.value = Number(row?.balance || 0);
  visible.value = true;
}

function openAccount(account) {
  target.value = {
    kind: "account",
    id: account.id,
    label: account.name,
    currency: account.currency || "USD",
  };
  balance.value = Number(account?.balance || 0);
  visible.value = true;
}

async function submit() {
  if (!target.value.id) return;
  saving.value = true;
  try {
    const amount = Number(balance.value).toFixed(2);
    if (target.value.kind === "account") await api.updateCardAccountBalance(target.value.id, amount);
    else await api.updateCardBalance(target.value.id, amount);
    ElMessage.success("余额已更新");
    visible.value = false;
    emit("saved");
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    saving.value = false;
  }
}

defineExpose({ open, openAccount });
</script>
