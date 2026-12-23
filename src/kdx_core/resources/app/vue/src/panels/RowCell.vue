<script setup lang="ts">
import { computed } from "vue";

import { valueState } from "../kdx";
import type { ColumnSpec } from "../kdx";
import { show } from "../source";
import { t } from "../state";
import MediaCell from "./MediaCell.vue";
import StateIcon from "./StateIcon.vue";

const props = defineProps<{ column: ColumnSpec; value: unknown }>();
const state = computed(() => (props.column.kind === "chip" ? valueState(props.value, props.column.states) : ""));
</script>

<template>
  <MediaCell v-if="column.kind === 'media'" :value="value" />
  <pre v-else-if="column.kind === 'code'" class="block">{{ show(value) }}</pre>
  <!-- a chip is a state word: shown in the page's language, the data stays English -->
  <span v-else-if="column.kind === 'chip'" class="chip" :class="state ? `state-${state}` : undefined"><StateIcon v-if="state" :state="state" />{{ t(show(value)) }}</span>
  <template v-else>{{ show(value, column.kind) }}</template>
</template>
