<script setup lang="ts">
import { computed, onUnmounted, reactive, watch } from "vue";

import { STATE_WORDS, cardValue, needsYou, unreadCard, urgent } from "../kdx";
import type { Area, CardValue, Status } from "../kdx";
import { t } from "../state";

// The top of Home: what needs the person, worst first, then the modules' numbers; the ones with
// nothing in them are folded.
const props = defineProps<{ status: Status | null; areas: Area[] }>();
const emit = defineEmits<{ go: [area: string, panel: string] }>();

const cards = computed(() => props.areas.flatMap((area) => (area.cards ?? []).map((card) => ({ area, card, key: `${area.id}.${card.id}` }))));
const values = reactive<Record<string, CardValue>>({});
const read = () =>
  cards.value.forEach(({ card, key }) => {
    cardValue(card).then((value) => (values[key] = value)).catch((reason) => (values[key] = unreadCard(reason)));
  });
watch(() => cards.value.map((item) => item.key).join(","), read, { immediate: true });
const timer = window.setInterval(read, 30000);
onUnmounted(() => window.clearInterval(timer));

const needs = computed(() => needsYou(props.status, props.areas, values, t));
const known = computed(() => props.status !== null && cards.value.every((item) => values[item.key]));
const quiet = computed(() => cards.value.filter((item) => values[item.key]?.zero && !urgent(values[item.key]?.state)));
const groups = computed(() =>
  [
    { fold: false, list: cards.value.filter((item) => !quiet.value.includes(item)) },
    { fold: true, list: quiet.value },
  ].filter((group) => group.list.length),
);
</script>

<template>
  <p class="big-sentence" :class="`state-${needs[0]?.word ?? 'ok'}`" role="status" data-home="now">
    {{ needs.length ? t("Needs you: {n}").replace("{n}", String(needs.length)) : known ? t("Nothing needs you") : t("Loading…") }}
  </p>
  <ul v-if="needs.length" class="needs">
    <li v-for="need in needs" :key="need.text">
      <button type="button" class="need" :class="`state-${need.word}`" @click="emit('go', need.area, need.panel)">
        <small class="muted">{{ t(STATE_WORDS[need.word]) }}</small> <span>{{ need.text }}</span>
      </button>
    </li>
  </ul>
  <component :is="group.fold ? 'details' : 'section'" v-for="group in groups" :key="String(group.fold)" :class="group.fold && 'fold'" :data-fold="group.fold ? 'quiet' : undefined">
    <summary v-if="group.fold">{{ t("Empty: {n}").replace("{n}", String(group.list.length)) }}</summary>
    <h2 v-else>{{ t("Your modules") }}</h2>
    <div class="tiles">
      <component
        :is="card.opens ? 'button' : 'div'"
        v-for="{ area, card, key } in group.list"
        :key="key"
        class="tile"
        :class="values[key]?.state ? `state-${values[key]?.state}` : ''"
        :data-card="key"
        :title="area.title"
        @click="card.opens && emit('go', area.id, card.opens)"
      >
        <strong>{{ values[key]?.text ?? "…" }}</strong><span class="muted">{{ card.label }}</span>
        <small v-if="values[key]?.state" class="muted">{{ t(STATE_WORDS[values[key].state!]) }}</small>
      </component>
    </div>
  </component>
</template>
