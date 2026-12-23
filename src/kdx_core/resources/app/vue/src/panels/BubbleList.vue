<script setup lang="ts">
import { computed } from "vue";

import { bubblesOf, ribbonBubble } from "../kdx";
import type { Counts } from "../kdx";
import { store, t } from "../state";
import StateIcon from "./StateIcon.vue";

// The counters beside a menu item; the item itself says the same in its aria-label.
const props = defineProps<{ counts: Counts; sum?: boolean }>();
const bubbles = computed(() => {
  const choice = store.prefs.settings.states ?? {};
  if (!props.sum) return bubblesOf(props.counts, choice, t);
  const one = ribbonBubble(props.counts, choice, t);
  return one ? [one] : [];
});
</script>

<template>
  <span v-if="bubbles.length" class="bubbles" aria-hidden="true">
    <span v-for="bubble in bubbles" :key="bubble.state" class="bubble" :class="[`state-${bubble.state}`, { dot: !bubble.text }]" :title="bubble.title">
      <StateIcon :state="bubble.state" />{{ bubble.text }}
    </span>
  </span>
</template>
