<template>
  <el-dialog v-model="visible" :title="form.id ? '编辑信用卡' : '新增信用卡'" width="560px">
    <el-form label-width="104px">
      <el-form-item label="所属账户">
        <el-select v-model="form.card_account_id" placeholder="选择持卡账户" style="width: 100%">
          <el-option
            v-for="a in accounts"
            :key="a.id"
            :label="a.issuer ? `${a.name} · ${a.issuer}` : a.name"
            :value="a.id"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="卡名称">
        <el-input v-model="form.name" placeholder="如 信用卡1" />
      </el-form-item>
      <el-form-item label="别名">
        <el-input
          v-model="form.alias"
          maxlength="100"
          show-word-limit
          placeholder="用途，如 流媒体专用 / 云服务专用"
        />
      </el-form-item>
      <el-form-item label="卡组织">
        <el-select v-model="form.brand" style="width: 180px">
          <el-option v-for="b in cardBrandOptions" :key="b.value" :label="b.label" :value="b.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="完整卡号">
        <el-input
          v-model="form.number"
          :placeholder="form.id && form.pan_stored ? '已保存，留空则不改动' : '13~19 位，可带空格'"
        />
        <p class="muted" style="margin: 6px 0 0; font-size: 12px; line-height: 1.5">
          卡号加密存在本机 data\cards.enc，不入数据库、不进导出和通知。不保存 CVV 和支付密码。
        </p>
      </el-form-item>
      <el-form-item label="币种">
        <el-input v-model="form.currency" style="width: 120px" />
      </el-form-item>
      <el-form-item v-if="!form.id && !followsAccount" label="当前余额">
        <el-input-number v-model="form.balance" :precision="2" :step="10" style="width: 180px" />
      </el-form-item>
      <el-form-item v-else-if="!form.id && followsAccount" label="余额">
        <span class="muted">跟随所属账户，不在这张卡上记余额。</span>
      </el-form-item>
      <el-form-item label="提前提醒">
        <el-input-number v-model="form.remind_days" :min="0" :max="365" style="width: 140px" />
        <span class="muted" style="margin-left: 8px">天，留空跟随全局；订阅可再覆盖</span>
      </el-form-item>
      <el-form-item label="状态">
        <el-radio-group v-model="form.status">
          <el-radio-button value="active">在用</el-radio-button>
          <el-radio-button value="archived">已归档</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="备注">
        <el-input
          v-model="form.notes"
          type="textarea"
          :rows="3"
          placeholder="额度、账单日、还款日、注意事项"
        />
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
import { cardBrandOptions } from "../labels";

const props = defineProps({ accounts: { type: Array, default: () => [] } });
const emit = defineEmits(["saved"]);

const visible = ref(false);
const saving = ref(false);
const form = reactive({
  id: null,
  card_account_id: null,
  name: "",
  alias: "",
  brand: "other",
  number: "",
  currency: "USD",
  balance: 0,
  remind_days: null,
  status: "active",
  notes: "",
  pan_stored: false,
});

const followsAccount = computed(
  () => props.accounts.find((item) => item.id === form.card_account_id)?.balance_mode === "account"
);

function open(row, accountId) {
  form.id = row?.id || null;
  form.card_account_id = row?.card_account_id || accountId || null;
  form.name = row?.name || "";
  form.alias = row?.alias || "";
  form.brand = row?.brand || "other";
  form.number = "";
  form.currency = row?.currency || "USD";
  form.balance = Number(row?.balance || 0);
  form.remind_days = row?.remind_days ?? null;
  form.status = row?.status || "active";
  form.notes = row?.notes || "";
  form.pan_stored = Boolean(row?.pan_stored);
  visible.value = true;
}

async function submit() {
  if (!form.card_account_id) return ElMessage.warning("请选择所属账户");
  if (!form.name.trim()) return ElMessage.warning("请填写卡名称");
  saving.value = true;
  try {
    const base = {
      name: form.name.trim(),
      alias: form.alias.trim(),
      brand: form.brand,
      currency: (form.currency || "USD").trim().toUpperCase(),
      remind_days: form.remind_days,
      status: form.status,
      notes: form.notes || null,
    };
    if (form.id) {
      await api.updateCard(form.id, { ...base, card_account_id: form.card_account_id });
      if (form.number.trim()) await api.setCardNumber(form.id, form.number.trim());
    } else {
      const created = await api.createCard({
        ...base,
        card_account_id: form.card_account_id,
        balance: Number(form.balance || 0).toFixed(2),
        number: form.number.trim() || null,
      });
      if (!created?.id) throw new Error("创建失败");
    }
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
