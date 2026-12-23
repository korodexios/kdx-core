<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { applyLook, BUBBLE_STATES, faintStates, STATE_ORDER, STATE_WORDS, stateColour, stateLookChange } from "../kdx";
import type { State, StateChoice } from "../kdx";
import { save, store, t } from "../state";
import StateIcon from "./StateIcon.vue";

// Settings: the colour of each state, which states show as bubbles, a number or a dot.
const problem = ref("");
const mine = computed<StateChoice>(() => store.prefs.settings.states ?? {});
const bubbles = computed(() => mine.value.bubbles ?? BUBBLE_STATES);
const colours = ref<Partial<Record<State, string>>>({});
const faint = ref<State[]>([]);
// the theme and the person's colours are on the page now: read what they came to
function read() {
  applyLook(store.prefs.settings);
  colours.value = Object.fromEntries(STATE_ORDER.map((state) => [state, stateColour(state) || mine.value.colors?.[state] || "#17161c"]));
  faint.value = faintStates();
}
watch(() => store.prefs.settings, read, { immediate: true });

async function change(changes: () => Promise<Record<string, unknown>>): Promise<boolean> {
  try {
    await save(await changes());
    problem.value = "";
    return true;
  } catch (reason) {
    problem.value = (reason as Error).message; // the daemon says what is wrong with a colour
    return false;
  }
}
const set = (next: StateChoice) => change(() => stateLookChange(mine.value, next));
async function pick(state: State, input: HTMLInputElement) {
  const before = colours.value[state] ?? "";
  if (!(await set({ ...mine.value, colors: { ...mine.value.colors, [state]: input.value } }))) input.value = before; // refused: the colour stays as it was
}
const toggle = (state: State, on: boolean) =>
  set({ ...mine.value, bubbles: BUBBLE_STATES.filter((item) => (item === state ? on : bubbles.value.includes(item))) });
const technical = (on: boolean) => change(async () => ({ settings: { technical: on ? "shown" : null } }));
</script>

<template>
  <div class="setting">
    <label for="look-technical">{{ t("Always show technical details") }}</label>
    <input id="look-technical" type="checkbox" :checked="store.prefs.settings.technical === 'shown'" @change="technical(($event.target as HTMLInputElement).checked)" />
  </div>
  <h2>{{ t("Status colours") }}</h2>
  <div v-for="state in STATE_ORDER" :key="state" class="setting">
    <label :for="`look-state-${state}`">{{ t(STATE_WORDS[state]) }}</label>
    <input :id="`look-state-${state}`" type="color" :value="colours[state]" @change="pick(state, $event.target as HTMLInputElement)" />
    <span class="chip" :class="`state-${state}`"><StateIcon :state="state" />{{ t(STATE_WORDS[state]) }}</span>
    <label v-if="BUBBLE_STATES.includes(state)" class="inline">
      <input :id="`look-bubble-${state}`" type="checkbox" :checked="bubbles.includes(state)" @change="toggle(state, ($event.target as HTMLInputElement).checked)" />
      {{ t("Show as a bubble") }}
    </label>
    <span v-if="faint.includes(state)" class="muted" role="status">{{ t("Too faint on this theme; the default is used.") }}</span>
  </div>
  <p v-if="problem" class="error" role="alert">{{ problem }}</p>
  <div class="setting">
    <label for="look-bubble-style">{{ t("Bubbles show") }}</label>
    <select id="look-bubble-style" :value="mine.bubble_style ?? 'number'" @change="set({ ...mine, bubble_style: ($event.target as HTMLSelectElement).value === 'dot' ? 'dot' : undefined })">
      <option value="number">{{ t("Number") }}</option>
      <option value="dot">{{ t("Dot") }}</option>
    </select>
    <button type="button" :disabled="!Object.keys(mine).length" @click="set({})">{{ t("Reset to defaults") }}</button>
  </div>
  <p class="muted">{{ t("A colour must stand out on the theme you use (3:1). The icon of each state stays, so colour is never the only sign.") }}</p>
  <p class="muted">{{ t("Same in a terminal:") }} <code>kdx ui look --state-color waiting=#b45309 --bubbles error,waiting --bubble-style dot --states-reset</code></p>
</template>
