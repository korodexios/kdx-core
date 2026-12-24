<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import {
  answersFor, api, argsFrom, doneWords, argvFrom, askedIn, drawMarkdown, field, filledFrom, filtered, firstOpen, itemInAddress, keyOf, lastQuestion,
  marked, openedByStep, outline, pathTo, PAUSE, runCommand, shownPages, STATE_WORDS, stateOf, textOf, writeItem,
} from "../kdx";
import type { PanelSpec, ReaderAction, ReaderText, Row } from "../kdx";
import { show, useSource } from "../source";
import { store, t } from "../state";
import FormPanel from "./FormPanel.vue";

// A list beside the whole text (kernel/ui_reader.py): the open item is part of the address, the
// answers stay in the bar under the text, and what happened is said there in words. A "pages" panel
// (kernel/ui_pages.py) is the same with its list as pages under pages; the list
// of a "search" (kernel/ui_search.py) answers the question in its field.
const props = defineProps<{ module: string; panel: PanelSpec }>();
const ROOM = 700; // the same breakpoint as reader.css
const PAGE = 200;
const FILTER_FROM = 6;

const search = props.panel.type === "search";
const here = `${props.module}/${props.panel.id}`;
const question = ref((search && lastQuestion.get(here)) || "");
const { data, error, loading, reload } = useSource(() => (search ? { ...props.panel, source: askedIn(props.panel.source ?? "", question.value) } : props.panel));
const root = ref<HTMLElement>();
const heading = ref<HTMLElement>();
const page = ref<HTMLElement>();
const filter = ref(question.value);
const limit = ref(PAGE);
const key = ref(itemInAddress(props.module, props.panel.id));
const view = ref<"list" | "item">(key.value ? "item" : "list");
const text = ref<ReaderText | null>(null);
const problem = ref("");
const asking = ref<ReaderAction | null>(null);
const busy = ref(false);
const said = ref<{ ok: boolean; words: string; output: string } | null>(null);
const place = ref(0);

const given = computed(() => (Array.isArray(data.value) ? (data.value as Row[]) : []).filter((row) => keyOf(props.panel, row)));
const pages = computed(() => (props.panel.type === "pages" ? outline(props.panel, given.value) : null));
const rows = computed(() => pages.value?.map((item) => item.row) ?? given.value);
const branches = ref<Set<string> | null>(null); // null until the first pages arrive
const matching = computed(() =>
  search ? rows.value : pages.value && !filter.value.trim() ? shownPages(pages.value, branches.value ?? new Set()).map((item) => item.row) : filtered(props.panel, rows.value, filter.value),
);
const pageOf = (item: Row) => (filter.value.trim() ? undefined : pages.value?.find((found) => found.row === item));
const path = computed(() => pathTo(pages.value ?? [], key.value));
const around = computed(() => {
  const at = pages.value?.findIndex((item) => item.key === key.value) ?? -1;
  return at < 0 ? [] : [rows.value[at - 1], rows.value[at + 1]];
});
function turnBranch(name: string) {
  const now = new Set(branches.value);
  if (!now.delete(name)) now.add(name);
  branches.value = now;
}
const reveal = () => { branches.value = new Set([...(branches.value ?? firstOpen(pages.value ?? [])), ...path.value.map((item) => item.key)]); };
// a search opens a page by its address before anything was asked
const row = computed(() => rows.value.find((item) => keyOf(props.panel, item) === key.value) ?? (search && key.value ? { [props.panel.item?.key ?? "id"]: key.value } : undefined));
const titleNow = computed(() => text.value?.title || (row.value && words(row.value, "title")) || key.value);
const answers = computed(() => (row.value ? answersFor(props.panel, row.value) : { others: [], danger: [] }));
const next = computed(() => rows.value[Math.min(place.value, rows.value.length - 1)]);
const commandOf = (action: ReaderAction) => store.commands.find((item) => item.path === action.command);
const words = (item: Row, name: "title" | "note" | "by" | "at") => {
  const value = field(props.panel, item, name);
  return value === null || value === undefined || value === "" ? "" : show(value, name === "at" ? "time" : undefined);
};
const about = (item: Row) => [words(item, "by"), words(item, "at")].filter(Boolean).join(" · ");
const stateName = (item: Row) => {
  const name = stateOf(props.panel, item);
  return name && t(STATE_WORDS[name]);
};
const narrow = () => (root.value?.clientWidth ?? ROOM + 1) <= ROOM;

let waiting = 0;
function askSoon() {
  if (!search) return;
  window.clearTimeout(waiting);
  waiting = window.setTimeout(() => {
    question.value = filter.value.trim();
    lastQuestion.set(here, question.value);
  }, PAUSE);
}

let turn = 0;
async function read() {
  const mine = ++turn;
  const item = row.value;
  if (!item) return;
  try {
    const found = textOf(props.panel, await api<unknown>(filledFrom(props.panel.detail?.source ?? "", item, true)));
    if (mine !== turn) return;
    problem.value = "";
    if (JSON.stringify(found) !== JSON.stringify(text.value)) text.value = found;
  } catch (reason) {
    if (mine === turn && !text.value) problem.value = (reason as Error).message;
  }
}

function open(wanted: string, push = false, focus = false) {
  if (busy.value) return;
  const same = wanted === key.value;
  key.value = wanted;
  view.value = "item";
  writeItem(props.module, props.panel.id, wanted, push);
  if (pages.value) reveal();
  if (!same) {
    text.value = null;
    problem.value = "";
    asking.value = null;
    said.value = null;
    void read();
  }
  void nextTick(() => {
    root.value?.querySelector('[aria-current="true"]')?.scrollIntoView?.({ block: "nearest" });
    if (focus && narrow()) heading.value?.focus();
  });
}

function toList() {
  if (openedByStep()) return window.history.back();
  view.value = "list";
  writeItem(props.module, props.panel.id, "", false);
}

// the list arrived, again or for the first time: with room for both the first item is open at once
watch(rows, (now) => {
  if (now.length && pages.value && !branches.value) reveal();
  const at = now.findIndex((item) => keyOf(props.panel, item) === key.value);
  if (at >= 0) place.value = at;
  if (key.value) void read();
  else if (now.length && !narrow() && !search) open(keyOf(props.panel, now[0]));
});
watch(text, (found) => {
  if (!found) return;
  void nextTick(() => page.value?.replaceChildren(found.kind === "markdown" ? drawMarkdown(found.text, titleNow.value) : found.text));
});

async function answer(action: ReaderAction) {
  const command = commandOf(action);
  if (!command || !row.value || busy.value) return;
  busy.value = true;
  asking.value = null;
  const result = await runCommand(command.path, argvFrom(command, argsFrom(action, row.value)));
  const last = result.output.split("\n").map((line) => line.trim()).filter(Boolean).slice(-3).join(" ");
  said.value = { ok: result.ok, words: result.ok ? doneWords(action, result.outcome, t("Done")) : `${t("Not done.")} ${last}`, output: result.output };
  busy.value = false;
  reload(); // the item may have changed, or left the list
}
function ask(action: ReaderAction) {
  said.value = null;
  if (action.form || action.confirm || action.danger) asking.value = action;
  else void answer(action);
}

const formOf = (action: ReaderAction, item: Row): PanelSpec => ({
  id: `${props.panel.id}-${action.id}`, type: "form", title: action.label, help: "", refresh: 0,
  command: action.command, args: argsFrom(action, item), fields: action.fields,
});

function follow() {
  const wanted = itemInAddress(props.module, props.panel.id);
  if (wanted) open(wanted, false, true);
  else view.value = "list";
}
function keys(event: KeyboardEvent) {
  const by = event.key === "j" ? 1 : event.key === "k" ? -1 : 0;
  if (!by || event.ctrlKey || event.metaKey || event.altKey || asking.value) return;
  if ((event.target as Element).closest?.("input, textarea, select")) return;
  const at = matching.value.findIndex((item) => keyOf(props.panel, item) === key.value);
  const wanted = matching.value[at < 0 ? 0 : Math.max(0, Math.min(matching.value.length - 1, at + by))];
  if (wanted) open(keyOf(props.panel, wanted));
}
onMounted(() => {
  window.addEventListener("popstate", follow);
  window.addEventListener("keydown", keys);
});
onBeforeUnmount(() => {
  window.removeEventListener("popstate", follow);
  window.removeEventListener("keydown", keys);
});
</script>

<template>
  <div ref="root" class="reader">
    <div class="reader-body" :data-view="view">
      <div class="reader-side">
        <p v-if="error" class="error reader-empty" role="alert">{{ error }}</p>
        <div v-if="search || filter || rows.length >= FILTER_FROM" class="reader-find">
          <input v-model="filter" type="search" :placeholder="t(search ? 'What do you look for?' : 'Filter the list')" :aria-label="t(search ? 'What do you look for?' : 'Filter the list')" @input="askSoon" />
          <small v-if="filter && !search" role="status">{{ matching.length }} / {{ rows.length }}</small>
        </div>
        <ul class="reader-list">
          <li v-for="item in matching.slice(0, limit)" :key="keyOf(panel, item)" :class="{ 'reader-page-row': pageOf(item) }" :style="{ paddingLeft: pageOf(item) && `${Math.min(6, pageOf(item)!.depth) * 16}px` }">
            <button v-if="pageOf(item)?.branch" type="button" class="reader-branch" :aria-expanded="branches?.has(keyOf(panel, item)) ?? false" :aria-label="t('Pages under {title}').replace('{title}', words(item, 'title'))" @click="turnBranch(keyOf(panel, item))">{{ branches?.has(keyOf(panel, item)) ? "▾" : "▸" }}</button>
            <span v-else-if="pageOf(item)" class="reader-branch" />
            <button type="button" class="reader-row" :aria-current="keyOf(panel, item) === key ? 'true' : undefined" @click="open(keyOf(panel, item), true, true)">
              <b><component :is="piece.hit ? 'mark' : 'span'" v-for="(piece, n) in marked(words(item, 'title') || keyOf(panel, item), search ? question : '')" :key="n">{{ piece.text }}</component></b>
              <small v-if="about(item)">{{ about(item) }}</small>
              <small v-if="words(item, 'note')" class="reader-note"><component :is="piece.hit ? 'mark' : 'span'" v-for="(piece, n) in marked(words(item, 'note'), search ? question : '')" :key="n">{{ piece.text }}</component></small>
              <span v-if="stateOf(panel, item)" :class="`reader-state state-${stateOf(panel, item)}`">● {{ stateName(item) }}</span>
            </button>
          </li>
          <li v-if="matching.length > limit"><button type="button" class="reader-row" @click="limit += PAGE">{{ t("Show more") }}</button></li>
          <li v-if="!matching.length && !error">
            <p class="reader-empty">{{ loading ? t("Loading…") : filter ? t("Nothing in the list matches.") : panel.empty || t("Nothing to show.") }}</p>
          </li>
        </ul>
      </div>
      <div class="reader-main">
        <div class="reader-scroll">
          <article :key="key" class="reader-page">
            <button type="button" class="rd-btn reader-back" @click="toList">‹ {{ t("Back to the list") }}</button>
            <template v-if="row">
              <nav v-if="path.length" class="reader-path" :aria-label="t('Where this page is')">
                <template v-for="item in path" :key="item.key"><button type="button" class="reader-link" @click="open(item.key, true, true)">{{ words(item.row, "title") }}</button><span aria-hidden="true">/</span></template>
              </nav>
              <h2 ref="heading" tabindex="-1">{{ titleNow }}</h2>
              <p class="reader-about">
                <span v-if="about(row)">{{ about(row) }}</span>
                <span v-if="stateOf(panel, row)" :class="`reader-state state-${stateOf(panel, row)}`">● {{ stateName(row) }}</span>
              </p>
              <p v-if="problem" class="error" role="alert">{{ problem }} <button type="button" class="rd-btn" @click="read">{{ t("Try again") }}</button></p>
              <p v-else-if="!text" class="muted">{{ t("Loading…") }}</p>
              <template v-else>
                <p v-if="text.warning" class="reader-warning"><b>{{ t("Warning") }}.</b> {{ text.warning }}</p>
                <p v-if="!text.text.trim()" class="muted">{{ t("Nothing to show.") }}</p>
                <div ref="page" :class="text.kind === 'markdown' ? 'md' : 'md md-plain'" />
                <nav v-if="around[0] || around[1]" class="reader-steps" :aria-label="t('Before and after this page')">
                  <button v-if="around[0]" type="button" class="rd-btn rd-before" @click="open(keyOf(panel, around[0]), true, true)"><small>‹ {{ t("Previous") }}</small><span>{{ words(around[0], "title") }}</span></button>
                  <span v-else />
                  <button v-if="around[1]" type="button" class="rd-btn rd-after" @click="open(keyOf(panel, around[1]), true, true)"><small>{{ t("Next") }} ›</small><span>{{ words(around[1], "title") }}</span></button>
                </nav>
              </template>
            </template>
            <p v-else-if="!loading && !said" class="muted">{{ key ? t("This item is no longer in the list.") : rows.length ? t("Pick something in the list.") : "" }}</p>
          </article>
        </div>
        <div v-if="said || busy || (row && panel.actions?.length)" class="reader-bar" role="group" :aria-label="t('Your answer')">
          <FormPanel v-if="asking?.form && row" :key="asking.id" :module="module" :panel="formOf(asking, row)" />
          <div class="reader-answers">
            <template v-if="asking && row">
              <p v-if="!asking.form" class="reader-said" role="status">{{ asking.ask || `${asking.label}?` }}</p>
              <button type="button" class="rd-btn" @click="asking = null; reload()">{{ asking.form ? t("Close") : t("Not now") }}</button>
              <button v-if="!asking.form" type="button" :class="`rd-btn ${asking.danger ? 'rd-no' : 'rd-go'}`" @click="answer(asking)">{{ asking.label }}</button>
            </template>
            <p v-else-if="busy" class="reader-said" role="status" aria-busy="true">{{ t("running") }}</p>
            <template v-else>
              <button v-for="action in answers.danger" :key="action.id" type="button" class="rd-btn rd-no rd-apart" :disabled="!commandOf(action)" @click="ask(action)">{{ action.label }}</button>
              <p v-if="said" :class="`reader-said${said.ok ? '' : ' failed'}`" role="status">{{ said.words }}</p>
              <button v-for="action in answers.others" :key="action.id" type="button" class="rd-btn" :disabled="!commandOf(action)" @click="ask(action)">{{ action.label }}</button>
              <button v-if="answers.main" type="button" class="rd-btn rd-go" :disabled="!commandOf(answers.main)" @click="ask(answers.main)">{{ answers.main.label }}</button>
              <button v-else-if="said && !row && next" type="button" class="rd-btn rd-go" @click="open(keyOf(panel, next), false, true)">{{ t("Next") }}</button>
            </template>
          </div>
          <details v-if="said && !asking" class="reader-output"><summary>{{ t("What the command said") }}</summary><pre>{{ said.output }}</pre></details>
        </div>
      </div>
    </div>
  </div>
</template>
