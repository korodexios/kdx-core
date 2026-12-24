<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";

import {
  access,
  ApiError,
  applyLook,
  areaCounts,
  declaredAreas,
  describeCounts,
  headed,
  keepConsole,
  loadTheme,
  manifest as loadManifest,
  menusOf,
  readRoute,
  signOut,
  startArea,
  status as loadStatus,
  upTime,
  visibleAreas,
  writeRoute,
} from "./kdx";
import type { Area, Counts, Manifest, Me, Status } from "./kdx";
import { useCounts } from "./counts";
import BubbleList from "./panels/BubbleList.vue";
import PanelCard from "./panels/PanelCard.vue";
import SignIn from "./SignIn.vue";
import { learn, loadMessages, loadState, save, store, t } from "./state";

// The same frame as the built-in shell: areas on the left (Home, one per module, Settings),
// the area's screens beside them, the chosen screen in the middle, a status bar below. The
// person's names, order, hiding, start area and look come from /api/v1/ui/prefs, so what they
// set in 'kdx ui' or 'kdx ui menu|look' shows here too.
const STATUS_MS = 15000;
const status = ref<Status | null>(null);
const me = ref<Me | null>(null);
const manifest = ref<Manifest | null>(null);
const error = ref("");
const locked = ref(false);
const offline = ref(false);
// signed in, but the console's data (the manifest, the daemon's state) is not for this person or
// not on this port: draw what your own modules answer instead
const closed = ref(false);
const where = reactive({ area: "", panel: "" });
const sideOpen = ref(false);
// a new key after signing in mounts every panel again, so each loads with the session
const session = ref(0);
let timer: number | undefined;

function fail(reason: unknown) {
  if (reason instanceof ApiError && reason.status === 401) locked.value = true;
  else if (reason instanceof ApiError && reason.status === 403) closed.value = true;
  else error.value = (reason as Error).message;
}

const locale = computed(() => store.prefs.settings.locale ?? "");

function refreshStatus() {
  if (closed.value || locked.value) return;
  loadStatus()
    .then((value) => {
      status.value = value;
      offline.value = false;
    })
    .catch((reason) => {
      if (reason instanceof ApiError && reason.status === 401) locked.value = true;
      else offline.value = !(reason instanceof ApiError && reason.status === 403);
    });
}

async function load() {
  locked.value = closed.value = false;
  error.value = "";
  void loadMessages(locale.value); // the sign-in page speaks too
  // no answer at all: go on, the status says that the daemon is offline
  const found = await access().catch(() => null);
  me.value = found?.me ?? null;
  closed.value = found?.is === "closed";
  if (found?.is === "signed-out") {
    locked.value = true;
    return;
  }
  await loadState();
  applyLook(store.prefs.settings);
  loadTheme().then(() => applyLook(store.prefs.settings)).catch(() => undefined);
  if (closed.value) return;
  refreshStatus();
  showManifest(locale.value);
}

const showManifest = (code: string) =>
  loadManifest(code).then((value) => {
    keepConsole(value, me.value?.role);
    learn(value);
    manifest.value = value;
  }).catch(fail);

const onHash = () => {
  const route = readRoute(window.location.hash);
  if (route) go(route.area, route.panel, false);
};

onMounted(() => {
  void load();
  timer = window.setInterval(refreshStatus, STATUS_MS);
  window.addEventListener("hashchange", onHash);
  phone?.addEventListener("change", onWidth);
});
onBeforeUnmount(() => {
  window.clearInterval(timer);
  window.removeEventListener("hashchange", onHash);
  phone?.removeEventListener("change", onWidth);
});
watch(locale, (code) => {
  void loadMessages(code);
  if (!closed.value) void showManifest(code);
});

function signedIn() {
  session.value += 1;
  void load();
}

// a fresh page: nothing the last person saw stays in it
const leave = () => signOut().finally(() => window.location.reload());

const areas = computed<Area[]>(() => visibleAreas(declaredAreas(manifest.value?.modules ?? [], t, manifest.value?.console_home), store.prefs));
const area = computed(() => areas.value.find((item) => item.id === where.area) ?? areas.value[0]);
const panel = computed(() => area.value?.panels.find((item) => item.id === where.panel) ?? area.value?.panels[0]);
const counts = useCounts(() => areas.value, () => !closed.value && !locked.value);
const countsOf = (route: string | undefined): Counts => counts.value[route ?? ""] ?? {};
const waits = (title: string, own: Counts) => describeCounts(title, own, store.prefs.settings.states ?? {}, t);
const labels = computed(() => store.prefs.layout.ribbon !== "icons");
const phone = window.matchMedia?.("(max-width: 699px)");
const onPhone = ref(phone?.matches ?? false);
const narrow = () => onPhone.value;
const onWidth = () => (onPhone.value = phone?.matches ?? false);
// one menu or two, a row of areas, or none: the project says it (core.ui.frame)
const menus = computed(() => menusOf(area.value, store.prefs.layout, manifest.value?.frame, onPhone.value));

// open where the person wants once both the manifest and their choices are in
watch([manifest, () => store.ready], () => {
  if (!manifest.value || !store.ready || where.area) return;
  const start = startArea(areas.value, store.prefs, window.location.hash);
  go(start.area, start.panel, false);
});

// step: a screen the person opened is one step for Back; the start and the address are not
function go(areaId: string, panelId = "", step = true) {
  const changed = areaId !== where.area;
  where.area = areaId;
  where.panel = panelId;
  const target = area.value;
  if (!target) return;
  writeRoute(target.id, panel.value?.id ?? "", step);
  // on a phone the list opens only when there is a choice to make
  sideOpen.value = changed && !panelId && narrow() && target.panels.length > 1;
  if (changed) void save({ layout: { area: target.id } }).catch(() => undefined);
}

function pick(panelId: string) {
  go(where.area, panelId);
  sideOpen.value = false;
}

// up and down walk the areas strip
function ribbonKeys(event: KeyboardEvent) {
  const items = [...(event.currentTarget as HTMLElement).querySelectorAll<HTMLElement>(".ribbon-item")];
  const step = ({ ArrowDown: 1, ArrowUp: -1 } as Record<string, number>)[event.key];
  const index = items.indexOf(document.activeElement as HTMLElement);
  if (!step || index < 0) return;
  event.preventDefault();
  items[(index + step + items.length) % items.length].focus();
}

const initial = (title: string) => title.trim().charAt(0).toUpperCase() || "?";
</script>

<template>
  <SignIn v-if="locked" @done="signedIn" />
  <div v-else :key="session" class="shell" :data-frame="menus.kind">
    <header class="topbar">
      <button v-if="menus.items === 'list'" type="button" class="narrow-only" :aria-label="t('Show the side list')" @click="sideOpen = !sideOpen">≡</button>
      <button type="button" class="brand" :title="t('Go to Home')" @click="go(areas[0]?.id ?? 'home')">@TITLE@</button>
      <span class="crumbs">{{ area?.title }}<template v-if="panel && area && area.panels.length > 1"> / {{ panel.title }}</template></span>
      <span class="grow"></span>
      <span v-if="status || offline" class="pill" :class="{ error: offline }" data-testid="state">
        {{ offline ? t("offline") : t(status?.app.state ?? "") }}
      </span>
      <button v-if="me?.name" type="button" data-testid="sign-out" @click="leave">{{ t("Sign out") }}</button>
    </header>
    <p v-if="offline" class="error" role="alert">
      {{ t("The daemon does not answer. The page tries again every 15 seconds; in a terminal, kdx status tells whether it runs.") }}
    </p>
    <p v-if="error" class="error">{{ error }}</p>
    <div class="body">
      <nav class="ribbon" :class="{ labels }" :aria-label="t('Areas')" @keydown="ribbonKeys">
        <template v-for="(item, index) in areas" :key="item.id">
          <span v-if="item.position === 'bottom' && areas[index - 1]?.position !== 'bottom'" class="spacer"></span>
          <button
            type="button"
            class="ribbon-item"
            :data-area="item.id"
            :title="item.title"
            :aria-label="waits(item.title, areaCounts(item, counts))"
            :aria-current="item.id === area?.id ? 'page' : undefined"
            @click="go(item.id)"
          >
            <span class="icon" aria-hidden="true">{{ initial(item.title) }}</span><span class="label">{{ item.title }}</span>
            <BubbleList :counts="areaCounts(item, counts)" sum />
          </button>
        </template>
      </nav>
      <aside v-if="area && menus.items === 'list'" class="side" :class="{ closed: !sideOpen }" :aria-label="t('Side list')">
        <h2>{{ area.title }}</h2>
        <template v-for="group in headed(area.panels)" :key="group.heading">
          <h3 v-if="group.heading" class="side-heading">{{ group.heading }}</h3>
          <button
            v-for="item in group.panels"
            :key="item.id"
            type="button"
            class="side-item"
            :data-panel="item.id"
            :title="item.help || undefined"
            :aria-label="waits(item.title, countsOf(item.counts))"
            :aria-current="item.id === panel?.id ? 'page' : undefined"
            @click="pick(item.id)"
          >
            <span class="label">{{ item.title }}</span><BubbleList :counts="countsOf(item.counts)" />
          </button>
        </template>
        <p v-if="!area.panels.length" class="muted">{{ t("This area declares nothing to list.") }}</p>
      </aside>
      <main @click="sideOpen = false">
        <nav v-if="area && menus.items === 'chips'" class="chips" :aria-label="t('Screens of this area')">
          <button
            v-for="item in area.panels"
            :key="item.id"
            type="button"
            class="chip-item"
            :data-panel="item.id"
            :title="item.help || undefined"
            :aria-label="waits(item.title, countsOf(item.counts))"
            :aria-current="item.id === panel?.id ? 'page' : undefined"
            @click="pick(item.id)"
          >
            <span class="label">{{ item.title }}</span><BubbleList :counts="countsOf(item.counts)" />
          </button>
        </nav>
        <template v-if="area && panel && !(closed && area.id === 'home')">
          <h1>{{ panel.title }}</h1>
          <PanelCard :key="`${area.id}.${panel.id}`" :module="panel.from ?? area.id" :panel="panel" :status="status" :areas="areas" solo @go="go" />
        </template>
        <p v-else-if="closed" class="muted">{{ t("There is nothing here for you yet.") }}</p>
        <p v-else-if="manifest" class="muted">{{ t("No module declares a [ui] table yet. Add one to a kdx_module.toml.") }}</p>
        <p
          v-for="issue in manifest?.issues ?? []"
          :key="`${issue.module}.${issue.panel ?? ''}.${issue.message}`"
          class="error"
        >
          {{ issue.module }}{{ issue.panel ? `.${issue.panel}` : "" }}: {{ issue.message }}
        </p>
      </main>
    </div>
    <footer class="statusbar">
      <span>{{ offline ? t("Daemon offline") : status ? `${t("Daemon")} ${t(status.app.state)}` : "" }}</span>
      <span v-if="status?.app.uptime_seconds !== undefined">{{ t("up") }} {{ upTime(status.app.uptime_seconds) }}</span>
      <span v-if="status?.app.version">v{{ status.app.version }}</span>
      <span class="grow"></span>
      <span>{{ me ? `${me.name} · ${me.role}` : "" }}</span>
    </footer>
  </div>
</template>
