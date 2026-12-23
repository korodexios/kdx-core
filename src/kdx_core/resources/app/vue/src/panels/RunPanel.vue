<script setup lang="ts">
import { computed, ref } from "vue";

import { STATE_WORDS, argvFrom, donePercent, formatted, moves, runArgs, runCommand } from "../kdx";
import type { PanelSpec, RunButton, RunData } from "../kdx";
import { useSource } from "../source";
import { store, t } from "../state";

// Work somebody waits for: a sentence, a bar, the steps in words, the log folded. Cancelling asks
// first and says what stays; a failed step can be tried again from there.
const props = defineProps<{ module: string; panel: PanelSpec }>();
const { data, error, loading } = useSource(() => props.panel);
const view = computed(() => data.value as RunData | undefined);
const percent = computed(() => (view.value ? donePercent(view.value) : null));
const small = computed(() =>
  view.value?.left === undefined ? "" : t("About {time} left").replace("{time}", formatted(view.value.left, "duration") ?? ""),
);
const asking = ref(false);
const busy = ref(false);
const output = ref("");
const known = (button?: RunButton) => store.commands.find((item) => item.path === button?.command);

async function press(button: RunButton | undefined, step = "") {
  const command = known(button);
  if (!command || !button || !view.value || busy.value) return;
  asking.value = false;
  busy.value = true;
  output.value = (await runCommand(command.path, argvFrom(command, runArgs(button, view.value, step)), (text) => (output.value = text))).output;
  busy.value = false;
}
</script>

<template>
  <p v-if="error" class="error">{{ error }}</p>
  <p v-else-if="loading" class="muted">{{ t("Loading…") }}</p>
  <div v-if="view" class="run-panel">
    <p class="big-sentence" :class="`state-${view.state}`" role="status">{{ view.sentence }}</p>
    <div v-if="percent !== null" class="run-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="Math.round(percent)" :aria-label="t('How far it is')">
      <i :class="`state-${view.state}`" :style="{ width: `${percent}%` }"></i>
    </div>
    <p v-if="small" class="muted">{{ small }}</p>
    <ol class="run-steps">
      <li v-for="step in view.steps" :key="step.id" :class="step.state ? `state-${step.state}` : 'later'" :data-step="step.id">
        <div class="run-line">
          <small class="state-word">{{ t(step.state ? STATE_WORDS[step.state] : "Not yet") }}</small>
          <span>{{ step.label }}</span>
          <small v-if="step.note" class="muted">{{ step.note }}</small>
        </div>
        <pre v-if="step.reason">{{ step.reason }}</pre>
        <button v-if="step.state === 'error' && known(panel.retry)" type="button" :disabled="busy" @click="press(panel.retry, step.id)">{{ t("Try again from here") }}</button>
      </li>
    </ol>
    <div v-if="moves(view) && known(panel.cancel)" class="run-ask">
      <button v-if="!asking" type="button" class="danger" :disabled="busy" @click="asking = true">{{ t("Cancel this work") }}</button>
      <template v-else>
        <p role="alert"><b>{{ t("Really cancel?") }}</b> {{ view.keeps }}</p>
        <button type="button" @click="asking = false">{{ t("Keep it running") }}</button>
        <button type="button" class="danger" @click="press(panel.cancel)">{{ t("Yes, cancel") }}</button>
      </template>
    </div>
    <details v-if="view.log" class="fold" data-fold="log"><summary>{{ t("Log") }}</summary><pre class="log">{{ view.log }}</pre></details>
    <div role="status" :aria-busy="busy"><pre v-if="output" class="terminal">{{ output }}</pre></div>
  </div>
</template>
