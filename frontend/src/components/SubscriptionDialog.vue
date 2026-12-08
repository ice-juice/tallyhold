<template>
  <el-dialog v-model="visible" :title="form.id ? '编辑订阅' : '新增订阅'" width="560px">
    <el-form label-width="104px">
      <el-form-item label="所属卡">
        <CardPicker v-model="form.card_id" :cards="cards" width="100%" />
      </el-form-item>
      <el-form-item label="订阅名称">
        <el-input v-model="form.name" placeholder="如 Netflix" />
      </el-form-item>
      <el-form-item label="商户">
        <el-input v-model="form.merchant" placeholder="账单上的商户名，可留空" />
      </el-form-item>
      <el-form-item label="扣费金额">
        <el-input-number v-model="form.amount" :min="0" :precision="2" :step="1" style="width: 180px" />
        <el-input v-model="form.currency" style="width: 90px; margin-left: 8px" />
      </el-form-item>
      <el-form-item label="扣费周期">
        <el-select v-model="form.billing_cycle" style="width: 180px" @change="syncNext">
          <el-option v-for="c in billingCycleOptions" :key="c.value" :label="c.label" :value="c.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="首次扣费日">
        <el-date-picker
          v-model="form.billing_start"
          type="date"
          value-format="YYYY-MM-DD"
          style="width: 180px"
          @change="syncNext"
        />
      </el-form-item>
      <el-form-item label="下次扣费日">
        <el-date-picker v-model="form.next_charge" type="date" value-format="YYYY-MM-DD" style="width: 180px" />
        <span class="muted" style="margin-left: 8px">按首次扣费日和周期自动算，可手改</span>
      </el-form-item>
      <el-form-item label="提前提醒">
        <el-input-number v-model="form.remind_days" :min="0" :max="365" style="width: 140px" />
        <span class="muted" style="margin-left: 8px">天，留空跟随卡 / 全局（当前 {{ fallbackDays }} 天）</span>
      </el-form-item>
      <el-form-item label="备注">
        <el-input v-model="form.notes" type="textarea" :rows="2" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import { api } from "../api";
import CardPicker from "./CardPicker.vue";
import { addBillingCyclesISO, billingCycleOptions, todayISO } from "../labels";

const props = defineProps({ cards: { type: Array, default: () => [] } });
const emit = defineEmits(["saved"]);

const visible = ref(false);
const saving = ref(false);
const form = reactive({
  id: null,
  card_id: null,
  name: "",
  merchant: "",
  amount: 0,
  currency: "USD",
  billing_cycle: "monthly",
  billing_start: todayISO(),
  next_charge: "",
  remind_days: null,
  notes: "",
});

const fallbackDays = computed(() => {
  const card = props.cards.find((c) => c.id === form.card_id);
  return card?.effective_remind_days ?? 7;
});

function syncNext() {
  if (!form.billing_start) return;
  form.next_charge = addBillingCyclesISO(form.billing_start, form.billing_cycle, 1);
}

function open(row, cardId) {
  form.id = row?.id || null;
  form.card_id = row?.card_id || cardId || props.cards[0]?.id || null;
  form.name = row?.name || "";
  form.merchant = row?.merchant || "";
  form.amount = Number(row?.amount || 0);
  form.currency = row?.currency || props.cards.find((c) => c.id === form.card_id)?.currency || "USD";
  form.billing_cycle = row?.billing_cycle || "monthly";
  form.billing_start = row?.billing_start || todayISO();
  form.next_charge = row?.next_charge || "";
  form.remind_days = row?.remind_days ?? null;
  form.notes = row?.notes || "";
  if (!form.next_charge) syncNext();
  visible.value = true;
}

async function submit() {
  if (!form.card_id) return ElMessage.warning("请选择所属卡");
  if (!form.name.trim()) return ElMessage.warning("请填写订阅名称");
  if (Number(form.amount) <= 0) return ElMessage.warning("扣费金额必须大于 0");
  saving.value = true;
  try {
    const body = {
      card_id: form.card_id,
      name: form.name.trim(),
      merchant: form.merchant.trim(),
      amount: Number(form.amount).toFixed(2),
      currency: (form.currency || "USD").trim().toUpperCase(),
      billing_cycle: form.billing_cycle,
      billing_start: form.billing_start || null,
      next_charge: form.next_charge || null,
      remind_days: form.remind_days,
      notes: form.notes || null,
    };
    if (form.id) await api.updateCardSubscription(form.id, body);
    else await api.createCardSubscription(body);
    ElMessage.success("已保存");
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
