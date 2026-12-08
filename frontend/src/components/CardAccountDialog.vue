<template>
  <el-dialog v-model="visible" :title="form.id ? '编辑持卡账户' : '新增持卡账户'" width="460px">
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
const form = reactive({ id: null, name: "", issuer: "", holder: "", notes: "" });

function open(row) {
  form.id = row?.id || null;
  form.name = row?.name || "";
  form.issuer = row?.issuer || "";
  form.holder = row?.holder || "";
  form.notes = row?.notes || "";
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
    };
    if (form.id) await api.updateCardAccount(form.id, body);
    else await api.createCardAccount(body);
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
