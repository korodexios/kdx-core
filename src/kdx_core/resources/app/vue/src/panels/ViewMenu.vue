<script setup lang="ts">
import { computed, ref } from "vue";

import { sortsOf, viewChange } from "../kdx";
import type { PanelSpec, RowView, StatusSpec } from "../kdx";
import { save, t } from "../state";

// Colour and order of the rows: the person's own choice, kept with their other preferences.
const props = defineProps<{ module: string; panel: PanelSpec; status: StatusSpec; view: RowView }>();
const problem = ref("");
const sorts = computed(() => sortsOf(props.status));
const change = (part: Partial<RowView>) =>
  save(viewChange(props.module, props.panel, { ...props.view, ...part }))
    .then(() => (problem.value = ""))
    .catch((reason: Error) => (problem.value = reason.message));
</script>

<template>
  <details class="view-menu">
    <summary :aria-label="t('View: colour and order of the rows')">{{ t("View") }}</summary>
    <div class="view-pop">
      <label><input type="checkbox" :checked="view.highlight" @change="change({ highlight: ($event.target as HTMLInputElement).checked })" /> {{ t("Colour rows by state") }}</label>
      <fieldset>
        <legend>{{ t("Sort rows") }}</legend>
        <label v-for="[sort, words] in sorts" :key="sort">
          <input type="radio" :name="`sort-${module}-${panel.id}`" :checked="view.sort === sort" @change="change({ sort })" /> {{ t(words) }}
        </label>
      </fieldset>
      <p class="muted">{{ t("Same in a terminal:") }} <code>kdx ui layout set --panel {{ module }}/{{ panel.id }} --highlight on --sort waiting_first</code></p>
      <p v-if="problem" class="error" role="alert">{{ problem }}</p>
    </div>
  </details>
</template>
