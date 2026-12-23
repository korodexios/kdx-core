<script setup lang="ts">
import { computed } from "vue";

import { chartOf, say, valueState } from "../kdx";
import type { ColumnSpec } from "../kdx";
import { show } from "../source";
import { t } from "../state";
import MediaCell from "./MediaCell.vue";
import StateIcon from "./StateIcon.vue";

const props = defineProps<{ column: ColumnSpec; value: unknown }>();
const state = computed(() => (props.column.kind === "chip" ? valueState(props.value, props.column.states) : ""));
const chart = computed(() => chartOf(props.column, props.value));
const words = computed(() => (chart.value ? say(t("{n} runs, {low} to {high}"), { n: String(chart.value.runs), low: chart.value.low, high: chart.value.high }) : ""));
</script>

<template>
  <MediaCell v-if="column.kind === 'media'" :value="value" />
  <pre v-else-if="column.kind === 'code'" class="block">{{ show(value) }}</pre>
  <!-- a chip is a state word: shown in the page's language, the data stays English -->
  <span v-else-if="column.kind === 'chip'" class="chip" :class="state ? `state-${state}` : undefined"><StateIcon v-if="state" :state="state" />{{ t(show(value)) }}</span>
  <span v-else-if="chart" class="cell-chart">
    <span class="n">{{ chart.number }}</span>
    <span v-if="chart.dots" class="mini-dots" role="img" :aria-label="words" :title="words"><i v-for="(at, index) in chart.dots" :key="index" :style="{ left: `${at}%` }"></i></span>
    <span v-else class="mini-bar" aria-hidden="true"><i :style="{ width: `${chart.bar}%` }"></i></span>
  </span>
  <template v-else>{{ show(value, column.kind) }}</template>
</template>
