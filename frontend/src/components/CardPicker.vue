<template>
  <el-select
    :model-value="modelValue"
    :placeholder="placeholder"
    :clearable="clearable"
    filterable
    :filter-method="filter"
    :style="{ width }"
    @update:model-value="(v) => emit('update:modelValue', v)"
    @visible-change="(v) => v && (keyword = '')"
  >
    <el-option-group v-for="group in groups" :key="group.name" :label="group.name">
      <el-option
        v-for="card in group.cards"
        :key="card.id"
        :label="card.display_name"
        :value="card.id"
      >
        <span>{{ card.name }}</span>
        <span v-if="card.alias" class="muted" style="margin-left: 6px">{{ card.alias }}</span>
        <span v-if="card.last4" class="muted" style="margin-left: 6px">·{{ card.last4 }}</span>
      </el-option>
    </el-option-group>
  </el-select>
</template>

<script setup>
import { computed, ref } from "vue";

const props = defineProps({
  modelValue: { type: [Number, String], default: null },
  cards: { type: Array, default: () => [] },
  placeholder: { type: String, default: "选择信用卡" },
  width: { type: String, default: "220px" },
  clearable: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue"]);

const keyword = ref("");

function filter(value) {
  keyword.value = (value || "").trim().toLowerCase();
}

const groups = computed(() => {
  const kw = keyword.value;
  const buckets = new Map();
  props.cards.forEach((card) => {
    if (kw) {
      const haystack = [card.name, card.alias, card.last4, card.card_account_name]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!haystack.includes(kw)) return;
    }
    const name = card.card_account_name || "未分组";
    if (!buckets.has(name)) buckets.set(name, []);
    buckets.get(name).push(card);
  });
  return [...buckets.entries()].map(([name, cards]) => ({ name, cards }));
});
</script>
