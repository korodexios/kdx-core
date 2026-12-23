<script setup lang="ts">
import { computed } from "vue";

import type { PanelSpec } from "../kdx";
import { useSource } from "../source";
import FieldList from "./FieldList.vue";

const props = defineProps<{ module: string; panel: PanelSpec }>();
const { data, error } = useSource(() => props.panel);
const pairs = computed<[string, unknown][]>(() =>
  data.value && typeof data.value === "object" ? Object.entries(data.value) : [["value", data.value]],
);
const place = computed(() => ({ area: props.module, panel: props.panel.id, technical: props.panel.technical, show: props.panel.show }));
</script>

<template>
  <p v-if="error" class="error">{{ error }}</p>
  <FieldList v-else :place="place" :pairs="pairs" />
</template>
