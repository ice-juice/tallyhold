<template>
  <div ref="host" class="table-fill">
    <el-table v-bind="$attrs" :height="height">
      <slot />
    </el-table>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";

defineOptions({ inheritAttrs: false });

const host = ref(null);
const height = ref(160);
let observer;

function measure() {
  const next = Math.floor(host.value?.clientHeight || 0);
  if (next >= 64) height.value = next;
}

onMounted(() => {
  measure();
  observer = new ResizeObserver(measure);
  if (host.value) observer.observe(host.value);
});

onBeforeUnmount(() => observer?.disconnect());
</script>
