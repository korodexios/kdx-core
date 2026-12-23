<script setup lang="ts">
import { computed, ref } from "vue";

import { mayShowToEveryone, say, showToEveryone, splitTechnical } from "../kdx";
import type { CellKind, FieldPlace, Pairs } from "../kdx";
import { show } from "../source";
import { store, t } from "../state";
import MarkdownText from "./MarkdownText.vue";

// The fields of one record: what people read, then a closed fold with ids, ETags and hashes.
const props = defineProps<{ place: FieldPlace; pairs: Pairs; kinds?: Record<string, CellKind>; labels?: Record<string, string> }>();
const problem = ref("");
const kept = ref(0);
const split = computed(() => {
  void kept.value; // a field shown to everyone leaves the fold
  return splitTechnical(props.place, props.pairs, store.prefs.settings.technical === "shown");
});
const keep = (name: string) =>
  showToEveryone(props.place, name)
    .then(() => (kept.value += 1))
    .catch((reason: Error) => (problem.value = reason.message));
</script>

<template>
  <table class="fields">
    <tbody>
      <tr v-for="[name, value] in split.shown" :key="name">
        <th scope="row">{{ labels?.[name] ?? name }}</th>
        <td><MarkdownText v-if="kinds?.[name] === 'markdown'" :text="show(value)" /><template v-else>{{ show(value, kinds?.[name]) }}</template></td>
      </tr>
    </tbody>
  </table>
  <details v-if="split.folded.length" class="technical">
    <summary>{{ say(t("Technical details ({count})"), { count: split.folded.length }) }}</summary>
    <table class="fields">
      <tbody>
        <tr v-for="[name, value] in split.folded" :key="name">
          <th scope="row">{{ labels?.[name] ?? name }}</th>
          <td>
            <code>{{ show(value, kinds?.[name]) }}</code>
            <button
              v-if="mayShowToEveryone(place, name)"
              type="button"
              class="small"
              :aria-label="say(t('Show {field} to everyone'), { field: name })"
              @click="keep(name)"
            >
              {{ t("Show to everyone") }}
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </details>
  <p v-if="problem" class="error" role="alert">{{ problem }}</p>
</template>
