<script setup lang="ts">
import { computed } from "vue";

import type { ColumnSpec, HeaderSort } from "../kdx";
import { t } from "../state";

// On a phone the rows are cards without a header: the same choice is a list above them.
defineProps<{ columns: ColumnSpec[] }>();
const by = defineModel<HeaderSort | null>({ required: true });
const choice = computed({
  get: () => (by.value ? `${by.value.down ? "▾" : "▴"}${by.value.key}` : ""),
  set: (value: string) => (by.value = value ? { key: value.slice(1), down: value[0] === "▾" } : null),
});
</script>

<template>
  <div class="sort-pick">
    <select v-model="choice" :aria-label="t('Sort rows')">
      <option value="">{{ t("Original order") }}</option>
      <template v-for="column in columns.filter((c) => c.key)" :key="column.key">
        <option v-for="arrow in ['▴', '▾']" :key="arrow" :value="arrow + column.key">{{ column.label }} {{ arrow }}</option>
      </template>
    </select>
  </div>
</template>
