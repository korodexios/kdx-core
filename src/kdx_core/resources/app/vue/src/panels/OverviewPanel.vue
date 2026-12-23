<script setup lang="ts">
import { computed } from "vue";

import { STATE_WORDS, amount, barWidth, formatted, partWidth, used } from "../kdx";
import type { OverviewData, PanelSpec } from "../kdx";
import { useSource } from "../source";
import { t } from "../state";

// Is everything all right: one sentence, then bars drawn to one scale, then the latest events.
const props = defineProps<{ module: string; panel: PanelSpec }>();
const { data, error, loading } = useSource(() => props.panel);
const view = computed(() => data.value as OverviewData | undefined);
</script>

<template>
  <p v-if="error" class="error">{{ error }}</p>
  <p v-else-if="loading" class="muted">{{ t("Loading…") }}</p>
  <div v-else-if="view" class="overview">
    <p class="big-sentence" :class="`state-${view.state}`" role="status">{{ view.sentence }}</p>
    <section v-for="bar in view.bars" :key="bar.label" class="ov-bar">
      <h2>
        {{ bar.label }}
        <small class="muted">{{ t("{used} of {total}").replace("{used}", amount(used(bar), bar.kind)).replace("{total}", amount(bar.total, bar.kind)) }}</small>
      </h2>
      <div class="ov-track" aria-hidden="true" :style="{ width: `${barWidth(bar, view.bars)}%` }">
        <i v-for="part in bar.parts" :key="part.label" :class="part.state && `state-${part.state}`" :title="part.label" :style="{ width: `${partWidth(part, bar)}%` }"></i>
      </div>
      <ul class="ov-parts">
        <li v-for="part in bar.parts" :key="part.label">
          {{ part.label }} <b>{{ amount(part.value, bar.kind) }}</b>
          <small v-if="part.state" class="muted">{{ t(STATE_WORDS[part.state]) }}</small>
        </li>
      </ul>
      <p v-if="bar.note" class="muted">{{ bar.note }}</p>
    </section>
    <template v-if="view.events.length">
      <h2>{{ t("Latest") }}</h2>
      <ul class="ov-events">
        <li v-for="(item, index) in view.events" :key="index">
          <time class="muted">{{ formatted(item.at, "time") ?? "" }}</time>
          <span>{{ item.text }}</span>
          <small v-if="item.state" class="muted">{{ t(STATE_WORDS[item.state]) }}</small>
        </li>
      </ul>
    </template>
    <p v-if="view.at" class="muted">{{ t("As of {time}").replace("{time}", formatted(view.at, "time") ?? "") }}</p>
  </div>
</template>
