<template>
  <div class="app-canvas">
    <div class="app-frame">
      <aside class="side">
        <div class="brand">
          <div class="brand-mark"></div>
          <h1>TallyHold</h1>
        </div>

        <div class="side-nav">
          <div class="nav-group">HOME</div>
          <nav class="nav-list">
            <router-link to="/dashboard" class="nav-item">
              <el-icon><Odometer /></el-icon>
              <span>仪表盘</span>
            </router-link>
            <router-link to="/accounts" class="nav-item">
              <el-icon><OfficeBuilding /></el-icon>
              <span>平台与账户</span>
            </router-link>
            <router-link to="/assets" class="nav-item">
              <el-icon><Monitor /></el-icon>
              <span>资产</span>
            </router-link>
            <router-link to="/calendar" class="nav-item">
              <el-icon><Calendar /></el-icon>
              <span>续费日历</span>
            </router-link>
            <router-link to="/notify-logs" class="nav-item">
              <el-icon><ChatDotRound /></el-icon>
              <span>通知日志</span>
            </router-link>
          </nav>

          <div class="nav-group">FINANCE</div>
          <nav class="nav-list">
            <router-link to="/payments" class="nav-item">
              <el-icon><Tickets /></el-icon>
              <span>缴费记录</span>
            </router-link>
            <router-link to="/pay-accounts" class="nav-item">
              <el-icon><Wallet /></el-icon>
              <span>缴费账户</span>
            </router-link>
            <router-link to="/bills" class="nav-item">
              <el-icon><TrendCharts /></el-icon>
              <span>出账报表</span>
            </router-link>
          </nav>

          <div class="nav-group">CARDS</div>
          <nav class="nav-list">
            <router-link to="/cards" class="nav-item">
              <el-icon><CreditCard /></el-icon>
              <span>信用卡</span>
            </router-link>
            <router-link to="/card-subscriptions" class="nav-item">
              <el-icon><Refresh /></el-icon>
              <span>订阅扣费</span>
            </router-link>
            <router-link to="/card-charges" class="nav-item">
              <el-icon><Tickets /></el-icon>
              <span>扣费记录</span>
            </router-link>
            <router-link to="/card-stats" class="nav-item">
              <el-icon><DataAnalysis /></el-icon>
              <span>扣费统计</span>
            </router-link>
          </nav>
        </div>

        <div class="side-footer">
          <div class="user-chip">
            <div class="user-avatar">本</div>
            <div>
              <strong>本机私有化</strong>
              <span>数据仅存本地</span>
            </div>
          </div>
          <router-link to="/settings" class="nav-item" style="margin-top: 10px">
            <el-icon><Setting /></el-icon>
            <span>系统设置</span>
          </router-link>
        </div>
      </aside>

      <div class="workspace">
        <header class="topbar">
          <h2>{{ title }}</h2>
          <input
            v-model="keyword"
            class="search-pill"
            placeholder="Search  资产昵称 / IP / 服务号"
            @keyup.enter="goSearch"
          />
          <div class="top-actions">
            <button class="icon-btn" title="刷新当前页" @click="reload">
              <el-icon><Refresh /></el-icon>
            </button>
            <button class="icon-btn" title="系统设置" @click="$router.push('/settings')">
              <el-icon><Setting /></el-icon>
            </button>
          </div>
        </header>
        <section class="main">
          <router-view v-slot="{ Component }">
            <keep-alive>
              <component :is="Component" />
            </keep-alive>
          </router-view>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

const route = useRoute();
const router = useRouter();
const keyword = ref("");
const title = computed(() => route.meta.title || "TallyHold");

function goSearch() {
  router.push({ path: "/assets", query: keyword.value ? { q: keyword.value } : {} });
}

function reload() {
  window.location.reload();
}
</script>
