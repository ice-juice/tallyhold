<template>
  <el-dialog v-model="visible" :title="`取消订阅 · ${sub?.name || ''}`" width="500px">
    <el-form label-width="90px">
      <el-form-item label="取消日期">
        <el-date-picker v-model="cancelDate" type="date" value-format="YYYY-MM-DD" style="width: 180px" />
      </el-form-item>
    </el-form>
    <ul class="cancel-notes">
      <li>
        <strong>{{ monthText }}</strong> 内已生成的扣费计划<strong>保留</strong>，仍需你确认结果
      </li>
      <li>
        <strong>{{ nextMonthText }}</strong> 起不再生成计划、不再提醒
      </li>
      <li>历史扣费记录全部保留，统计照旧</li>
    </ul>
    <template #footer>
      <el-button @click="visible = false">返回</el-button>
      <el-button type="danger" :loading="saving" @click="submit">取消订阅</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref } from "vue";
import { ElMessage } from "element-plus";
import { api } from "../api";
import { todayISO } from "../labels";

const emit = defineEmits(["done"]);
const visible = ref(false);
const saving = ref(false);
const sub = ref(null);
const cancelDate = ref(todayISO());

const monthText = computed(() => {
  const [y, m] = (cancelDate.value || todayISO()).split("-");
  return `${y} 年 ${Number(m)} 月`;
});

const nextMonthText = computed(() => {
  const [y, m] = (cancelDate.value || todayISO()).split("-").map(Number);
  return m === 12 ? `${y + 1} 年 1 月` : `${y} 年 ${m + 1} 月`;
});

function open(row) {
  sub.value = row;
  cancelDate.value = todayISO();
  visible.value = true;
}

async function submit() {
  if (!sub.value) return;
  saving.value = true;
  try {
    const res = await api.cancelCardSubscription(sub.value.id, { cancel_date: cancelDate.value });
    ElMessage.success(`已取消，保留 ${res.kept} 笔待确认，清除 ${res.removed} 笔后续计划`);
    visible.value = false;
    emit("done");
  } catch (e) {
    ElMessage.error(e.message);
  } finally {
    saving.value = false;
  }
}

defineExpose({ open });
</script>

<style scoped>
.cancel-notes {
  margin: 4px 0 0;
  padding-left: 18px;
  color: var(--text-sub);
  font-size: 13px;
  line-height: 1.9;
}
.cancel-notes strong {
  color: var(--text);
}
</style>
