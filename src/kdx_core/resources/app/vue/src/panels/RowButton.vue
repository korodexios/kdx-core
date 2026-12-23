<script setup lang="ts">
import { ref } from "vue";

import type { ButtonSpec } from "../kdx";
import { t } from "../state";

const props = defineProps<{ action: ButtonSpec; disabled: boolean }>();
const emit = defineEmits<{ run: [] }>();
const armed = ref(false);

// A button that confirms (or is dangerous) needs a second click; a form asks in its own Run.
function click() {
  if ((props.action.confirm || props.action.danger) && !props.action.form && !armed.value) {
    armed.value = true;
    window.setTimeout(() => (armed.value = false), 5000);
    return;
  }
  armed.value = false;
  emit("run");
}
</script>

<template>
  <button type="button" :class="{ danger: action.danger }" :disabled="disabled" @click="click">
    {{ armed ? t("Click again to run") : action.label }}
  </button>
</template>
