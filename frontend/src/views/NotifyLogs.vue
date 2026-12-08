<template>
  <div class="page-fill">
    <div class="page-head">
      <h2>通知日志</h2>
      <el-space>
        <el-select v-model="kind" clearable placeholder="全部种类" style="width: 150px" @change="reload">
          <el-option v-for="(lab, val) in notifyKindLabel" :key="val" :label="lab" :value="val" />
        </el-select>
        <el-select v-model="channel" clearable placeholder="全部渠道" style="width: 140px" @change="reload">
          <el-option v-for="(lab, val) in notifyChannelLabel" :key="val" :label="lab" :value="val" />
        </el-select>
        <el-button @click="load">
          <el-icon style="margin-right: 4px"><Refresh /></el-icon>
          刷新
        </el-button>
      </el-space>
    </div>
    <p class="muted" style="margin-top: -10px; margin-bottom: 18px; font-size: 13px">
      记录实际发出的 Telegram / 邮件 / Bark 通知（测试、续费摘要、余额预警等）。去重跳过的不记。密钥不会写入日志。
    </p>

    <div class="panel fill-table">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px">
        <h3 style="margin: 0">发送记录</h3>
        <div style="font-size: 13px; color: var(--text-sub)">共 {{ total }} 条</div>
      </div>

      <TableFill :data="items" size="small" v-loading="loading" empty-text="暂无通知记录" scrollbar-always-on>
        <el-table-column prop="created_at" label="时间" width="170" />
        <el-table-column label="种类" width="120">
          <template #default="{ row }">
            <el-tag size="small" :type="kindTag(row.kind)">{{ notifyKindLabel[row.kind] || row.kind }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="渠道" width="110">
          <template #default="{ row }">
            {{ notifyChannelLabel[row.channel] || row.channel }}
          </template>
        </el-table-column>
        <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column prop="target_summary" label="目标" min-width="160" show-overflow-tooltip />
        <el-table-column label="结果" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? "成功" : "失败" }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column width="90" class-name="col-ops">
          <template #default="{ row }">
            <el-button link type="primary" @click="open(row)">正文</el-button>
          </template>
        </el-table-column>
      </TableFill>

      <div style="display: flex; justify-content: flex-end; margin-top: 16px">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          background
          @current-change="load"
          @size-change="reload"
        />
      </div>
    </div>

    <el-dialog v-model="vis" title="通知正文" width="640px">
      <div v-if="current" class="log-detail">
        <div class="meta">
          <span>{{ current.created_at }}</span>
          <el-tag size="small" :type="kindTag(current.kind)">{{ notifyKindLabel[current.kind] || current.kind }}</el-tag>
          <span>{{ notifyChannelLabel[current.channel] || current.channel }}</span>
          <el-tag size="small" :type="current.ok ? 'success' : 'danger'">{{ current.ok ? "成功" : "失败" }}</el-tag>
        </div>
        <h4>{{ current.title }}</h4>
        <p class="muted" style="margin: 0 0 10px; font-size: 13px">{{ current.target_summary || "—" }}</p>
        <pre class="body">{{ current.body || "（无正文）" }}</pre>
        <p v-if="current.error" class="error">错误：{{ current.error }}</p>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref } from "vue";
import { api } from "../api";
import { notifyChannelLabel, notifyKindLabel } from "../labels";
import TableFill from "../components/TableFill.vue";
import { usePageLoad } from "../usePageLoad";

const kind = ref("");
const channel = ref("");
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);
const items = ref([]);
const loading = ref(false);
const vis = ref(false);
const current = ref(null);

function kindTag(value) {
  if (value === "test") return "info";
  if (value === "upcoming") return "warning";
  if (value === "renewed") return "success";
  if (value === "plan_change" || value === "traffic_pack") return "warning";
  if (value === "threshold" || value === "gap") return "danger";
  return "";
}

function reload() {
  page.value = 1;
  load();
}

async function load() {
  loading.value = true;
  try {
    const data = await api.notifyLogs({
      kind: kind.value,
      channel: channel.value,
      page: page.value,
      page_size: pageSize.value,
    });
    items.value = data.items || [];
    total.value = data.total || 0;
    page.value = data.page || page.value;
    pageSize.value = data.page_size || pageSize.value;
  } finally {
    loading.value = false;
  }
}

async function open(row) {
  current.value = row;
  vis.value = true;
  try {
    current.value = await api.notifyLog(row.id);
  } catch {
    current.value = row;
  }
}

usePageLoad(load);
</script>

<style scoped>
.log-detail h4 {
  margin: 10px 0 8px;
  font-size: 16px;
  color: var(--text);
}
.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  color: var(--text-sub);
  font-size: 13px;
}
.body {
  margin: 0;
  padding: 14px 16px;
  background: #f7f8fc;
  border: 1px solid var(--line);
  border-radius: 12px;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text);
}
.error {
  margin: 12px 0 0;
  color: var(--danger);
  font-size: 13px;
}
</style>
