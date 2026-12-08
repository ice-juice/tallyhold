<template>
  <div class="page-fill">
    <div class="page-head">
      <h2>缴费账户</h2>
      <el-button type="primary" @click="open()">
        <el-icon style="margin-right: 4px"><Plus /></el-icon>
        新增缴费账户
      </el-button>
    </div>
    <p class="muted" style="margin-top: -10px; margin-bottom: 18px; font-size: 13px">
      登记实际打款所用的外部渠道（支付宝、USDT 钱包、交易所账户等）。缴费时关联以便追踪与凭据报销。
    </p>

    <div class="panel fill-table">
      <TableFill :data="items" size="small" scrollbar-always-on>
        <el-table-column label="图标" width="80">
          <template #default="{ row }">
            <el-image
              v-if="row.icon_url"
              :src="row.icon_url"
              fit="cover"
              style="width: 36px; height: 36px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.15)"
            />
            <span v-else class="muted">无</span>
          </template>
        </el-table-column>
        <el-table-column prop="platform" label="平台" width="140">
          <template #default="{ row }">
            <el-tag size="small">{{ row.platform }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="账户名称" min-width="140">
          <template #default="{ row }">
            <span style="font-weight: 600; color: #1d2433">{{ row.name }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="email" label="邮箱" min-width="180">
          <template #default="{ row }">{{ row.email || "—" }}</template>
        </el-table-column>
        <el-table-column prop="phone" label="手机号" width="140">
          <template #default="{ row }">{{ row.phone || "—" }}</template>
        </el-table-column>
        <el-table-column prop="identifier" label="关联账号" min-width="180">
          <template #default="{ row }">
            <span style="font-family: monospace; color: #6d5efc">{{ row.identifier || "—" }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="notes" label="备注" min-width="140" show-overflow-tooltip />
        <el-table-column width="160" class-name="col-ops">
          <template #default="{ row }">
            <el-button link type="primary" @click="open(row)">编辑</el-button>
            <el-button link type="danger" @click="del(row)">删除</el-button>
          </template>
        </el-table-column>
      </TableFill>
    </div>

    <!-- 弹窗 -->
    <el-dialog v-model="vis" :title="form.id ? '编辑缴费账户' : '新增缴费账户'" width="520px">
      <el-form label-width="100px">
        <el-form-item label="出款平台">
          <el-input v-model="form.platform" placeholder="支付宝 / USDT 钱包名 / 交易所名称" />
        </el-form-item>
        <el-form-item label="账户名称">
          <el-input v-model="form.name" placeholder="如 支付宝主号、OKX-1" />
        </el-form-item>
        <el-form-item label="关联邮箱"><el-input v-model="form.email" /></el-form-item>
        <el-form-item label="关联手机"><el-input v-model="form.phone" /></el-form-item>
        <el-form-item label="账号/地址">
          <el-input v-model="form.identifier" placeholder="钱包地址、UID、账号登录名等" />
        </el-form-item>
        <el-form-item label="备注说明"><el-input v-model="form.notes" type="textarea" :rows="2" /></el-form-item>
        <el-form-item v-if="form.id" label="账户图标">
          <input type="file" accept=".png,.jpg,.jpeg,.webp,.gif" @change="onIcon" />
          <div v-if="form.icon_url" style="margin-top: 10px; display: flex; align-items: center; gap: 12px">
            <el-image :src="form.icon_url" style="width: 56px; height: 56px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.2)" fit="cover" />
            <el-button link type="danger" @click="clearIcon">移除当前图标</el-button>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="vis = false">取消</el-button>
        <el-button type="primary" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { api } from "../api";
import TableFill from "../components/TableFill.vue";
import { usePageLoad } from "../usePageLoad";

const items = ref([]);
const vis = ref(false);
const form = ref({});

async function load() {
  items.value = await api.payAccounts();
}

function open(row) {
  form.value = row
    ? { ...row }
    : { name: "", platform: "", email: "", phone: "", identifier: "", notes: "" };
  vis.value = true;
}

async function save() {
  const body = {
    name: form.value.name,
    platform: form.value.platform,
    email: form.value.email,
    phone: form.value.phone,
    identifier: form.value.identifier,
    notes: form.value.notes,
  };
  if (form.value.id) {
    const saved = await api.updatePayAccount(form.value.id, body);
    form.value = saved;
    ElMessage.success("已保存");
  } else {
    const created = await api.createPayAccount(body);
    vis.value = false;
    ElMessage.success("已创建，可再编辑上传图标");
    await load();
    open(created);
    return;
  }
  vis.value = false;
  load();
}

async function onIcon(ev) {
  const file = ev.target.files?.[0];
  if (!file || !form.value.id) return;
  form.value = await api.uploadPayAccountIcon(form.value.id, file);
  ElMessage.success("图标已上传");
  load();
}

async function clearIcon() {
  form.value = await api.deletePayAccountIcon(form.value.id);
  load();
}

async function del(row) {
  await ElMessageBox.confirm("删除后，已关联的缴费记录会去掉该账户，记录本身保留。", "删除缴费账户");
  await api.deletePayAccount(row.id);
  load();
}

usePageLoad(load);
</script>
