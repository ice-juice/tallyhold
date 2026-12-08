<template>
  <el-dialog v-model="visible" title="更新卡余额" width="420px">
    <div v-if="card" class="muted" style="margin-bottom: 12px">
      {{ card.display_name }}
    </div>
    <el-form label-width="90px">
      <el-form-item label="当前余额">
        <el-input-number v-model="balance" :precision="2" :step="10" style="width: 180px" />
        <span class="muted" style="margin-left: 8px">{{ card?.currency }}</span>
      </el-form-item>
    </el-form>
    <p class="muted" style="margin: 0; font-size: 12px; line-height: 1.6">
      直接填当前最新余额，保存后覆盖旧值。这里不记流水，只用于判断余额是否够下一轮扣费。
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
const card = ref(null);
const balance = ref(0);

function open(row) {
  card.value = row;
  balance.value = Number(row?.balance || 0);
  visible.value = true;
}

async function submit() {
  if (!card.value) return;
  saving.value = true;
  try {
    await api.updateCardBalance(card.value.id, Number(balance.value).toFixed(2));
    ElMessage.success("余额已更新");
    visible.value = false;
    emit("saved");
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    saving.value = false;
  }
}

defineExpose({ open });
</script>
