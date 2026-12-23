<script setup lang="ts">
import { computed, onMounted, ref } from "vue";

import { applyLook, contrast, loadTheme, locales } from "../kdx";
import type { Area, PanelSpec, Status } from "../kdx";
import { save, store, t } from "../state";
import StateLook from "./StateLook.vue";

// Theme, accent colour, density, text size, language and ribbon labels: the same preferences
// the built-in shell and 'kdx ui look' / 'kdx ui theme set' / 'kdx locale set' change.
defineProps<{ module: string; panel: PanelSpec; status: Status | null; areas: Area[] }>();
defineEmits<{ go: [area: string, panel: string] }>();
const themes = ref<string[]>([]);
const active = ref("");
const languages = ref<string[]>(["en"]);
const problem = ref("");
const look = computed(() => store.prefs.settings);

onMounted(() => {
  loadTheme().then((answer) => {
    themes.value = answer.themes.map((theme) => theme.name);
    active.value = answer.active;
    applyLook(store.prefs.settings); // the theme's tokens came back: the person's look goes over them again
  }).catch(() => undefined);
  locales().then((codes) => (languages.value = codes)).catch(() => undefined);
});

async function change(settings: Record<string, string | null>) {
  try {
    await save({ settings });
    problem.value = "";
  } catch (reason) {
    problem.value = (reason as Error).message;
    return;
  }
  if ("theme" in settings) await loadTheme().then((answer) => (active.value = answer.active)).catch(() => undefined);
  applyLook(store.prefs.settings);
}

const ribbon = (labels: boolean) => save({ layout: { ribbon: labels ? "labels" : "icons" } });
const background = () => getComputedStyle(document.documentElement).getPropertyValue("--kdx-bg").trim();
const weak = computed(() => {
  const bg = background();
  return look.value.accent && /^#[0-9a-f]{6}$/i.test(bg) ? contrast(look.value.accent, bg) < 3 : false;
});
</script>

<template>
  <div class="setting">
    <label for="look-theme">{{ t("Theme") }}</label>
    <select id="look-theme" :value="active" @change="change({ theme: ($event.target as HTMLSelectElement).value })">
      <option v-for="name in themes" :key="name" :value="name">{{ name }}</option>
    </select>
  </div>
  <div class="setting">
    <label for="look-accent">{{ t("Accent colour") }}</label>
    <input id="look-accent" type="color" :value="look.accent ?? '#5b3fd1'" @change="change({ accent: ($event.target as HTMLInputElement).value })" />
    <button type="button" :disabled="!look.accent" @click="change({ accent: null })">{{ t("Use the theme's colour") }}</button>
  </div>
  <p v-if="weak" class="error" role="status">{{ t("This colour is hard to see on this theme: at least 3:1 is needed.") }}</p>
  <div class="setting">
    <label for="look-density">{{ t("Density") }}</label>
    <select id="look-density" :value="look.density ?? 'comfortable'" @change="change({ density: ($event.target as HTMLSelectElement).value === 'compact' ? 'compact' : null })">
      <option value="comfortable">{{ t("Comfortable") }}</option>
      <option value="compact">{{ t("Compact") }}</option>
    </select>
  </div>
  <div class="setting">
    <label for="look-size">{{ t("Text size") }}</label>
    <select id="look-size" :value="look.font_size ?? 'normal'" @change="change({ font_size: ($event.target as HTMLSelectElement).value === 'normal' ? null : ($event.target as HTMLSelectElement).value })">
      <option value="small">{{ t("Small") }}</option>
      <option value="normal">{{ t("Normal") }}</option>
      <option value="large">{{ t("Large") }}</option>
    </select>
  </div>
  <div class="setting">
    <label for="look-language">{{ t("Language") }}</label>
    <select id="look-language" :value="look.locale ?? ''" @change="change({ locale: ($event.target as HTMLSelectElement).value || null })">
      <option value="">{{ t("auto") }}</option>
      <option v-for="code in languages" :key="code" :value="code">{{ code }}</option>
    </select>
  </div>
  <div class="setting">
    <label for="look-labels">{{ t("Names beside the icons") }}</label>
    <input id="look-labels" type="checkbox" :checked="store.prefs.layout.ribbon !== 'icons'" @change="ribbon(($event.target as HTMLInputElement).checked)" />
  </div>
  <p v-if="problem" class="error">{{ problem }}</p>
  <p class="muted">{{ t("Same in a terminal:") }} <code>kdx ui theme set NAME · kdx ui look --accent #5b3fd1 --density compact · kdx locale set sk</code></p>
  <StateLook />
</template>
