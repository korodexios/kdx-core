<script setup lang="ts">
import { computed, ref } from "vue";

import { HOME, SETTINGS, moveArea } from "../kdx";
import type { Area, PanelSpec, Status } from "../kdx";
import { save, store, t } from "../state";

// Rename, hide and order the areas, pick where the app opens: prefs 'nav' and
// settings.start_area, the same as 'kdx ui menu' and the shell's Menu page.
const props = defineProps<{ module: string; panel: PanelSpec; status: Status | null; areas: Area[] }>();
defineEmits<{ go: [area: string, panel: string] }>();
const problem = ref("");
const hidden = computed(() => {
  const shown = new Set(props.areas.map((area) => area.id));
  return Object.entries(store.prefs.nav).filter(([id, own]) => own.hidden && !shown.has(id)).map(([id]) => id);
});

async function change(changes: Record<string, unknown>) {
  try {
    await save(changes);
    problem.value = "";
  } catch (reason) {
    problem.value = (reason as Error).message;
  }
}

const nav = (id: string, field: string, value: unknown) => change({ nav: { [id]: { [field]: value } } });
function move(index: number, step: number) {
  const order = moveArea(props.areas, index, step);
  if (order) void change({ nav: order });
}
const starts = computed(() => [[HOME, t("Home")], ["last", t("Where I left off")], ...props.areas.filter((a) => a.id !== HOME).map((a) => [a.id, a.title])]);
</script>

<template>
  <div class="setting">
    <label for="menu-start">{{ t("Open on") }}</label>
    <select id="menu-start" :value="store.prefs.settings.start_area ?? HOME" @change="change({ settings: { start_area: ($event.target as HTMLSelectElement).value === HOME ? null : ($event.target as HTMLSelectElement).value } })">
      <option v-for="[id, title] in starts" :key="id" :value="id">{{ title }}</option>
    </select>
  </div>
  <div v-for="(area, index) in areas" :key="area.id" class="menu-row">
    <input
      type="text"
      :aria-label="`${t('Name for')} ${area.title}`"
      :placeholder="area.title"
      :value="store.prefs.nav[area.id]?.label ?? ''"
      @change="nav(area.id, 'label', ($event.target as HTMLInputElement).value.trim() || null)"
    />
    <label><input type="checkbox" checked :disabled="area.id === SETTINGS" @change="nav(area.id, 'hidden', true)" /> {{ t("Shown") }}</label>
    <button type="button" :disabled="index === 0" @click="move(index, -1)">{{ t("Up") }}</button>
    <button type="button" :disabled="index === areas.length - 1" @click="move(index, 1)">{{ t("Down") }}</button>
  </div>
  <div v-for="id in hidden" :key="id" class="menu-row">
    <span class="grow">{{ id }}</span>
    <button type="button" @click="nav(id, 'hidden', null)">{{ t("Show again") }}</button>
  </div>
  <p v-if="problem" class="error">{{ problem }}</p>
  <p class="muted">{{ t("Same in a terminal:") }} <code>kdx ui menu --order home,commands --rename commands=Run --hide activity · kdx ui look --start last</code></p>
</template>
