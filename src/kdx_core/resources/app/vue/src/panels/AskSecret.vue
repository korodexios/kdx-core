<script setup lang="ts">
import { onMounted, ref } from "vue";

import { t } from "../state";

// A password for one row, asked on the spot: it goes into the request body and nowhere else.
defineProps<{ title: string }>();
const emit = defineEmits<{ send: [value: string]; close: [] }>();
const value = ref("");
const field = ref<HTMLInputElement>();
onMounted(() => field.value?.focus());
const submit = () => {
  if (value.value) emit("send", value.value);
};
</script>

<template>
  <form class="row ask-secret" @submit.prevent="submit">
    <label for="ask-secret">{{ title }}</label>
    <input id="ask-secret" ref="field" v-model="value" type="password" autocomplete="new-password" />
    <button type="submit" class="primary">{{ t("Save") }}</button>
    <button type="button" @click="emit('close')">{{ t("Cancel") }}</button>
  </form>
</template>
