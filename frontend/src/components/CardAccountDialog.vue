<template>
  <el-dialog v-model="visible" :title="form.id ? '编辑持卡账户' : '新增持卡账户'" width="520px">
    <el-form label-width="90px">
      <el-form-item label="账户名称">
        <el-input v-model="form.name" placeholder="如 账户A" />
      </el-form-item>
      <el-form-item label="银行/机构">
        <el-input v-model="form.issuer" placeholder="如 招商银行" />
      </el-form-item>
      <el-form-item label="户名">
        <el-input v-model="form.holder" placeholder="可留空" />
      </el-form-item>
      <el-form-item label="余额">
        <el-radio-group v-model="form.balance_mode">
          <el-radio value="account">跟随账户</el-radio>
          <el-radio value="card">各卡独立</el-radio>
        </el-radio-group>
        <p class="muted" style="margin: 6px 0 0; font-size: 12px; line-height: 1.5">
          <template v-if="form.balance_mode === 'account'">
            这个账户只有一笔余额。名下信用卡的待扣都和这笔比，不再各自统计余额。
          </template>
          <template v-else>每张信用卡自己记余额，和这个账户无关。</template>
        </p>
      </el-form-item>
      <template v-if="form.balance_mode === 'account'">
        <el-form-item label="账户币种">
          <el-input v-model="form.currency" style="width: 120px" />
        </el-form-item>
        <el-form-item label="当前余额">
          <el-input-number v-model="form.balance" :precision="2" :step="10" style="width: 180px" />
        </el-form-item>
      </template>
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
import { reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import { api } from "../api";

const emit = defineEmits(["saved"]);
const visible = ref(false);
const saving = ref(false);
const form = reactive({
  id: null,
  name: "",
  issuer: "",
  holder: "",
  notes: "",
  balance_mode: "card",
  currency: "USD",
  balance: 0,
});

function open(row) {
  form.id = row?.id || null;
  form.name = row?.name || "";
  form.issuer = row?.issuer || "";
  form.holder = row?.holder || "";
  form.notes = row?.notes || "";
  form.balance_mode = row?.balance_mode === "account" ? "account" : "card";
  form.currency = row?.currency || "USD";
  form.balance = Number(row?.balance || 0);
  visible.value = true;
}

async function submit() {
  if (!form.name.trim()) return ElMessage.warning("请填写账户名称");
  saving.value = true;
  try {
    const body = {
      name: form.name.trim(),
      issuer: form.issuer.trim() || null,
      holder: form.holder.trim() || null,
      notes: form.notes || null,
      balance_mode: form.balance_mode,
      currency: (form.currency || "USD").trim().toUpperCase(),
    };
    const saved = form.id
      ? await api.updateCardAccount(form.id, body)
      : await api.createCardAccount(body);
    if (form.balance_mode === "account") {
      await api.updateCardAccountBalance(saved.id, Number(form.balance || 0).toFixed(2));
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
