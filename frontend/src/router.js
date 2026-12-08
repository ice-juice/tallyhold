import { createRouter, createWebHistory } from "vue-router";
import MainLayout from "./layouts/MainLayout.vue";
import Dashboard from "./views/Dashboard.vue";
import Accounts from "./views/Accounts.vue";
import Assets from "./views/Assets.vue";
import Bills from "./views/Bills.vue";
import Payments from "./views/Payments.vue";
import PayAccounts from "./views/PayAccounts.vue";
import Calendar from "./views/Calendar.vue";
import Settings from "./views/Settings.vue";
import NotifyLogs from "./views/NotifyLogs.vue";
import Cards from "./views/Cards.vue";
import CardSubscriptions from "./views/CardSubscriptions.vue";
import CardCharges from "./views/CardCharges.vue";
import CardStats from "./views/CardStats.vue";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/",
      component: MainLayout,
      children: [
        { path: "", redirect: "/dashboard" },
        { path: "dashboard", component: Dashboard, meta: { title: "仪表盘" } },
        { path: "accounts", component: Accounts, meta: { title: "平台与账户" } },
        { path: "assets", component: Assets, meta: { title: "资产" } },
        { path: "payments", component: Payments, meta: { title: "缴费记录" } },
        { path: "pay-accounts", component: PayAccounts, meta: { title: "缴费账户" } },
        { path: "bills", component: Bills, meta: { title: "出账报表" } },
        { path: "cards", component: Cards, meta: { title: "信用卡" } },
        { path: "card-subscriptions", component: CardSubscriptions, meta: { title: "订阅扣费" } },
        { path: "card-charges", component: CardCharges, meta: { title: "扣费记录" } },
        { path: "card-stats", component: CardStats, meta: { title: "扣费统计" } },
        { path: "calendar", component: Calendar, meta: { title: "续费日历" } },
        { path: "notify-logs", component: NotifyLogs, meta: { title: "通知日志" } },
        { path: "settings", component: Settings, meta: { title: "设置" } },
      ],
    },
  ],
});

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · TallyHold` : "TallyHold";
});

export default router;
