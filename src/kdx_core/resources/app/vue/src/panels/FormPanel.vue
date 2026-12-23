<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";

import { argvFrom, foldsAway, missingIn, runCommand, say, splitSecrets } from "../kdx";
import type { CliArgSpec, PanelSpec, RowPlan, Scalar } from "../kdx";
import { save, store, t } from "../state";
import FormField from "./FormField.vue";

// `row`: a form opened from a table row; its values lead, and nothing of it is remembered.
const props = defineProps<{ module: string; panel: PanelSpec; row?: { plan: RowPlan; confirm: boolean } }>();
const emit = defineEmits<{ ran: []; close: [] }>();
const key = computed(() => `${props.module}.${props.panel.id}`);
const command = computed(() => store.commands.find((item) => item.path === props.panel.command));
const values = ref<Record<string, Scalar>>({});
const output = ref("");
const problem = ref("");
const armed = ref(false);
const foldOpen = ref(false);
const form = ref<HTMLFormElement>();

const folds = (arg: CliArgSpec) => foldsAway(arg, props.panel.fields, props.row?.plan.filled);
const visible = computed(() => (command.value?.args ?? []).filter((arg) => !folds(arg)));
const folded = computed(() => (command.value?.args ?? []).filter(folds));
const labelOf = (arg: CliArgSpec) => props.panel.fields?.[arg.dest]?.label ?? (arg.positional ? arg.dest : arg.flags[arg.flags.length - 1]);

const defaults = () => ({ ...(props.panel.args ?? {}), ...(store.prefs.defaults[key.value] ?? {}) });

// Forms read the remembered values once, when the saved choices have arrived.
watch(
  () => store.ready,
  (ready) => {
    if (!ready) return;
    values.value = props.row ? { ...props.row.plan.values } : { ...defaults(), ...(store.prefs.values[key.value] ?? {}) };
    if (!props.row) return;
    // the person asked for this form: bring it into view and start in the first field left to fill
    void nextTick(() => {
      form.value?.querySelector<HTMLElement>(":scope > .field :is(input, select, textarea)")?.focus();
      form.value?.scrollIntoView?.({ block: "nearest" });
    });
  },
  { immediate: true },
);

const busy = ref(false);

async function submit() {
  if (!command.value || busy.value) return; // the second click of a double click runs nothing
  const missing = missingIn(command.value, values.value);
  problem.value = missing ? say(t("{field} is required."), { field: labelOf(missing) }) : "";
  if (missing) {
    if (folds(missing)) foldOpen.value = true;
    return;
  }
  if (props.row?.confirm && !armed.value) {
    armed.value = true;
    window.setTimeout(() => (armed.value = false), 5000);
    return;
  }
  armed.value = false;
  busy.value = true;
  const { open, secret } = splitSecrets(command.value, values.value, props.panel.fields);
  try {
    // remembering the values is a comfort: when that fails the command still runs
    if (!props.row) await save({ values: { [key.value]: open } }).catch(() => undefined);
    const result = await runCommand(command.value.path, argvFrom(command.value, open), (text) => (output.value = text), secret);
    output.value = result.output;
    values.value = open; // a secret leaves the page once it is sent
    emit("ran");
  } finally {
    busy.value = false;
  }
}

function keepDefaults() {
  if (!command.value) return;
  const { open } = splitSecrets(command.value, values.value, props.panel.fields);
  save({ defaults: { [key.value]: open } }).catch((reason: Error) => (output.value = reason.message));
}
</script>

<template>
  <p v-if="store.ready && !command" class="muted">{{ panel.command }}</p>
  <form v-else-if="command" ref="form" :class="{ 'row-form': row }" @submit.prevent="submit">
    <h3 v-if="row">{{ row.plan.title }}</h3>
    <FormField
      v-for="arg in visible"
      :id="`field-${key}-${arg.dest}`"
      :key="arg.dest"
      v-model="values[arg.dest]"
      :arg="arg"
      :label="labelOf(arg)"
      :fields="panel.fields"
    />
    <details v-if="folded.length" class="technical" :open="foldOpen" @toggle="foldOpen = ($event.target as HTMLDetailsElement).open">
      <summary>{{ say(t("Technical details ({count})"), { count: folded.length }) }}</summary>
      <FormField
        v-for="arg in folded"
        :id="`field-${key}-${arg.dest}`"
        :key="arg.dest"
        v-model="values[arg.dest]"
        :arg="arg"
        :label="labelOf(arg)"
        :fields="panel.fields"
      />
    </details>
    <p v-if="problem" class="error" role="alert">{{ problem }}</p>
    <div class="row">
      <button type="submit" class="primary" :disabled="busy">{{ armed ? t("Click again to run") : t("Run") }}</button>
      <button v-if="row" type="button" @click="emit('close')">{{ t("Close") }}</button>
      <template v-else>
        <button type="button" @click="keepDefaults">{{ t("Save as default") }}</button>
        <button type="button" @click="values = defaults()">{{ t("Restore defaults") }}</button>
      </template>
    </div>
    <div role="status" :aria-busy="busy"><pre v-if="output" class="terminal">{{ output }}</pre></div>
  </form>
</template>
