<script setup lang="ts">
import { computed } from "vue";

import { isSecret } from "../kdx";
import type { CliArgSpec, PanelSpec, Scalar } from "../kdx";

// One argument of a command as a form field; panel.fields may name it, mask it or give it more room.
// modelValue is `unknown` on purpose: Vue casts a prop typed boolean, and an empty text would become true
const props = defineProps<{ arg: CliArgSpec; label: string; fields?: PanelSpec["fields"]; id: string; modelValue: unknown }>();
const emit = defineEmits<{ "update:modelValue": [value: Scalar] }>();
const value = computed({ get: () => props.modelValue as Scalar | undefined, set: (now) => emit("update:modelValue", now ?? "") });
const spec = computed(() => props.fields?.[props.arg.dest]);
const hint = computed(() => (props.arg.default != null ? `default: ${String(props.arg.default)}` : ""));
</script>

<template>
  <div class="field">
    <label :for="id">{{ label }}</label>
    <input v-if="arg.kind === 'flag'" :id="id" v-model="value" type="checkbox" />
    <select v-else-if="arg.choices.length" :id="id" v-model="value">
      <option value="">(default)</option>
      <option v-for="choice in arg.choices" :key="choice">{{ choice }}</option>
    </select>
    <textarea v-else-if="spec?.kind === 'textarea'" :id="id" v-model="value as string" :rows="spec.rows ?? 4" :placeholder="hint"></textarea>
    <input
      v-else
      :id="id"
      v-model="value"
      :autocomplete="isSecret(arg, fields) ? 'new-password' : undefined"
      :type="isSecret(arg, fields) ? 'password' : arg.kind === 'int' || arg.kind === 'float' ? 'number' : 'text'"
      :placeholder="hint"
    />
    <small v-if="arg.help" class="muted">{{ arg.help }}</small>
  </div>
</template>
