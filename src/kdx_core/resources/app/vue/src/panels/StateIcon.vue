<script setup lang="ts">
import { STATE_ICONS } from "../kdx";
import type { State } from "../kdx";

// The drawing of a state, beside its word: a colour never stands alone.
defineProps<{ state: State }>();
</script>

<template>
  <svg class="state-icon" viewBox="0 0 24 24" width="12" height="12" aria-hidden="true"><path :d="STATE_ICONS[state]" /></svg>
</template>
