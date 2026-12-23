<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from "vue";

import {
  api, appliesTo, argvFrom, askCounts, consoleAllows, dig, fillRow, nextSort, rowArgs, rowPlan, rowState, rowTitle, runCommand, say,
  scaled, sortedBy, sortRows, STATE_WORDS, viewOf, withStatus,
} from "../kdx";
import type { ButtonSpec, CellKind, ColumnSpec, Pairs, PanelSpec, HeaderSort, State } from "../kdx";
import { useSource } from "../source";
import { store, t } from "../state";
import AskSecret from "./AskSecret.vue";
import FieldList from "./FieldList.vue";
import FormPanel from "./FormPanel.vue";
import RowButton from "./RowButton.vue";
import RowCell from "./RowCell.vue";
import SortPick from "./SortPick.vue";
import StateIcon from "./StateIcon.vue";
import ViewMenu from "./ViewMenu.vue";

// A table of rows: their state, the buttons of each row, and what a button opens under the table.
type Opened =
  | { is: "record"; title: string; pairs: Pairs }
  | { is: "form" | "secret"; action: ButtonSpec; row: unknown };

const props = defineProps<{ module: string; panel: PanelSpec }>();
const { data, error, loading, reload } = useSource(() => props.panel);
const all = computed(() => (Array.isArray(data.value) ? (data.value as unknown[]) : []));
const columns = computed<ColumnSpec[]>(() => {
  const first = all.value[0];
  const declared = props.panel.columns?.length
    ? props.panel.columns
    : first && typeof first === "object"
      ? Object.keys(first).map((key) => ({ key, label: key }))
      : [{ key: "", label: "value" }];
  return scaled(withStatus(declared, props.panel.status), all.value);
});
const view = computed(() => viewOf(store.prefs.layout, props.module, props.panel));
const by = ref<HeaderSort | null>(null);
const rows = computed(() => sortedBy(props.panel.status ? sortRows(all.value, props.panel.status, view.value.sort) : all.value, by.value));
const actions = computed(() => props.panel.actions ?? []);
const buttons = computed(() => actions.value.length > 0 || props.panel.detail !== undefined);
const cell = (row: unknown, column: ColumnSpec) => (column.key ? dig(row, column.key) : row);
const stateOfRow = (row: unknown): State | "" => (props.panel.status && view.value.highlight ? rowState(props.panel.status, row) : "");
const stateWords = (state: State) => say(t("State: {state}"), { state: t(STATE_WORDS[state]) });

const opened = shallowRef<Opened | null>(null);
const output = ref("");
const busy = ref(false);
const under = ref<HTMLElement>();
watch(opened, (now) => {
  if (now) void nextTick(() => under.value?.scrollIntoView?.({ block: "nearest" }));
});

const commandOf = (action: ButtonSpec) => store.commands.find((item) => item.path === action.command);
const allowed = (action: ButtonSpec) => {
  const command = commandOf(action);
  return Boolean(command?.remote && consoleAllows(command.role));
};
function refresh() {
  reload();
  askCounts();
}
async function run(action: ButtonSpec, row: unknown, secrets: Record<string, string> = {}) {
  const command = commandOf(action);
  if (!command || busy.value) return;
  opened.value = null;
  output.value = "";
  busy.value = true;
  const result = await runCommand(command.path, argvFrom(command, rowArgs(action.args, row)), (text) => (output.value = text), secrets);
  output.value = result.output;
  busy.value = false;
  refresh();
}
function press(action: ButtonSpec, row: unknown) {
  if (!action.form && !action.secret) return void run(action, row);
  output.value = "";
  opened.value = { is: action.form ? "form" : "secret", action, row };
}
async function record(row: unknown) {
  const detail = props.panel.detail;
  if (!detail) return;
  try {
    const found = dig(await api<unknown>(fillRow(detail.source, row, true)), detail.path);
    output.value = "";
    opened.value = { is: "record", title: rowTitle(columns.value, row), pairs: found && typeof found === "object" ? Object.entries(found) : [["value", found]] };
  } catch (reason) {
    output.value = (reason as Error).message;
  }
}

const place = computed(() => ({ area: props.module, panel: props.panel.id, technical: props.panel.detail?.technical, show: props.panel.detail?.show }));
const kinds = computed<Record<string, CellKind>>(() => ({
  ...Object.fromEntries(columns.value.filter((c) => c.kind).map((c) => [c.key, c.kind!])), ...props.panel.detail?.kinds,
}));
const labels = computed(() => Object.fromEntries(columns.value.filter((c) => c.label).map((c) => [c.key, c.label])));
// the form of the open button: fixed while it is open, although the rows load again under it
const form = computed(() => {
  const now = opened.value;
  if (now?.is !== "form") return null;
  const { action, row } = now;
  const panel: PanelSpec = { id: `${props.panel.id}-${action.id}`, type: "form", title: "", help: "", refresh: 0, command: action.command, fields: action.fields };
  return { panel, row: { plan: rowPlan(action, row, columns.value, commandOf(action), t), confirm: action.confirm || action.danger } };
});
const secret = computed(() => (opened.value?.is === "secret" ? opened.value : null));
const openings = ref(0);
watch(opened, () => (openings.value += 1), { flush: "sync" });
</script>

<template>
  <p v-if="error" class="error">{{ error }}</p>
  <ViewMenu v-if="panel.status && all.length" :module="module" :panel="panel" :status="panel.status" :view="view" />
  <SortPick v-if="all.length" v-model="by" :columns="columns" />
  <table v-if="!error || data !== undefined" class="rows">
    <thead>
      <tr>
        <th v-for="column in columns" :key="column.key" :aria-sort="by?.key !== column.key ? 'none' : by.down ? 'descending' : 'ascending'">
          <button type="button" class="sort" @click="by = nextSort(by, column.key)">
            {{ column.label }}<span class="arrow" aria-hidden="true">{{ by?.key !== column.key ? "" : by.down ? "▾" : "▴" }}</span>
          </button>
        </th>
        <th v-if="buttons"></th>
      </tr>
    </thead>
    <tbody :class="{ tinted: panel.status && view.highlight }">
      <tr v-for="(row, index) in rows" :key="index" :class="stateOfRow(row) ? `state-${stateOfRow(row)}` : undefined" :aria-label="rowTitle(columns, row) || undefined">
        <td v-for="(column, at) in columns" :key="column.key" :data-label="column.label || undefined">
          <template v-for="state in at === 0 ? [stateOfRow(row)] : []" :key="state">
            <span v-if="state" class="row-state" :title="stateWords(state)"><StateIcon :state="state" /><span class="sr-only">{{ stateWords(state) }}. </span></span>
          </template>
          <RowCell :column="column" :value="cell(row, column)" />
        </td>
        <td v-if="buttons" class="row-actions">
          <button v-if="panel.detail" type="button" @click="record(row)">{{ t("Details") }}</button>
          <template v-for="action in actions" :key="action.id">
            <RowButton v-if="appliesTo(action, row)" :action="action" :disabled="busy || !allowed(action)" @run="press(action, row)" />
          </template>
        </td>
      </tr>
      <tr v-if="!rows.length">
        <td :colspan="columns.length + Number(buttons)" class="muted">{{ loading ? t("Loading…") : t("Nothing to show.") }}</td>
      </tr>
    </tbody>
  </table>
  <div ref="under" :class="{ 'row-open': opened }">
    <template v-if="opened?.is === 'record'">
      <h3>{{ opened.title }}</h3>
      <FieldList :place="place" :pairs="opened.pairs" :kinds="kinds" :labels="labels" />
      <button type="button" @click="opened = null">{{ t("Close") }}</button>
    </template>
    <FormPanel v-else-if="form" :key="openings" :module="module" :panel="form.panel" :row="form.row" @ran="refresh" @close="opened = null" />
    <AskSecret
      v-else-if="secret"
      :key="openings"
      :title="`${secret.action.label}: ${rowTitle(columns, secret.row)}`"
      @send="(value) => run(secret!.action, secret!.row, { [secret!.action.secret!]: value })"
      @close="opened = null"
    />
  </div>
  <div role="status" :aria-busy="busy"><pre v-if="output" class="terminal">{{ output }}</pre></div>
</template>
