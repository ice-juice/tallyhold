<template>
  <div>
    <div class="page-head">
      <h2>续费日历</h2>
      <el-date-picker v-model="cursor" type="month" value-format="YYYY-MM" @change="onMonth" />
    </div>
    <div class="panel">
      <div class="cal-grid">
        <div class="weekday" v-for="w in weeks" :key="w">周{{ w }}</div>
        <div class="cal-cell" v-for="(cell, i) in cells" :key="i" :style="{ visibility: cell ? 'visible' : 'hidden' }">
          <div v-if="cell">
            <div class="d">{{ cell.day }}</div>
            <div v-for="item in cell.items" :key="item.id" class="cal-item" :title="`${item.nickname} · ${item.currency} ${item.price}`">
              {{ item.nickname }} · {{ item.currency }} {{ item.price }}
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { api } from "../api";
import { usePageLoad } from "../usePageLoad";

const weeks = ["一", "二", "三", "四", "五", "六", "日"];
const now = new Date();
const route = useRoute();
const router = useRouter();
const qy = Number(route.query.year);
const qm = Number(route.query.month);
const cursor = ref(
  qy && qm
    ? `${qy}-${String(qm).padStart(2, "0")}`
    : `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`
);
const cells = ref([]);

function onMonth() {
  const [y, m] = cursor.value.split("-").map(Number);
  router.replace({ query: { year: y, month: m } });
  load();
}

async function load() {
  const [y, m] = cursor.value.split("-").map(Number);
  const data = await api.calendar(y, m);
  const first = new Date(y, m - 1, 1);
  let weekday = first.getDay();
  weekday = weekday === 0 ? 6 : weekday - 1;
  const last = new Date(y, m, 0).getDate();
  const list = Array(weekday).fill(null);
  for (let d = 1; d <= last; d++) {
    list.push({ day: d, items: data.days?.[String(d)] || [] });
  }
  cells.value = list;
}

usePageLoad(load);
</script>
