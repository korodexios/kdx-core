<script setup lang="ts">
import { computed } from "vue";
import type { Component } from "vue";

import type { Area, PanelSpec, Status } from "../kdx";
import { overrideFor } from "../overrides";
import { t } from "../state";
import AppearancePanel from "./AppearancePanel.vue";
import { GENERIC } from "./generic";
import HomePanel from "./HomePanel.vue";
import MenuPanel from "./MenuPanel.vue";

// The app's own screens (Home, Settings) beside the generic drawing of every panel type.
const BUILTIN: Record<string, Component> = { home: HomePanel, appearance: AppearancePanel, menu: MenuPanel };

const props = defineProps<{ module: string; panel: PanelSpec; status?: Status | null; areas?: Area[]; solo?: boolean }>();
const emit = defineEmits<{ go: [area: string, panel: string] }>();
const builtin = computed(() => BUILTIN[props.panel.type as string]);
const component = computed(
  () => overrideFor(props.module, props.panel.id) ?? builtin.value ?? GENERIC[props.panel.type],
);
</script>

<template>
  <section class="card panel" :class="{ solo }" :data-panel-card="`${module}.${panel.id}`">
    <h2>{{ panel.title }}</h2>
    <p v-if="panel.help" class="muted">{{ panel.help }}</p>
    <component
      :is="component"
      v-if="builtin"
      :module="module"
      :panel="panel"
      :status="status ?? null"
      :areas="areas ?? []"
      @go="(area: string, id: string) => emit('go', area, id)"
    />
    <component :is="component" v-else :module="module" :panel="panel" />
    <p v-if="panel.terminal" class="muted terminal-line">{{ t("Same in a terminal:") }} <code>{{ panel.terminal }}</code></p>
  </section>
</template>
