import { computed, ref, watchEffect } from "vue";

import { api, dig, formatted, onTopics } from "./kdx";
import type { CellKind, PanelSpec } from "./kdx";

// Load a panel's source once, again every 'refresh' seconds, and again whenever a bus event
// named in 'refresh_on' arrives (one shared event stream for all panels).
export function useSource(panel: () => PanelSpec) {
  const data = ref<unknown>(undefined);
  const error = ref("");
  let again = (): void => undefined;
  // what the load depends on, by value: a saved preference draws the menu anew, not this panel's rows
  const wanted = computed(() => {
    const { source, path, refresh, refresh_on } = panel();
    return JSON.stringify({ source, path, refresh, refresh_on });
  });
  watchEffect((onCleanup) => {
    const spec = JSON.parse(wanted.value) as Pick<PanelSpec, "source" | "path" | "refresh" | "refresh_on">;
    let alive = true;
    const load = async () => {
      try {
        const payload = await api<unknown>(spec.source ?? "");
        if (alive) {
          data.value = dig(payload, spec.path ?? "");
          error.value = "";
        }
      } catch (reason) {
        if (alive) error.value = (reason as Error).message;
      }
    };
    again = () => void load();
    void load();
    const timer = spec.refresh > 0 ? window.setInterval(() => void load(), spec.refresh * 1000) : undefined;
    const unsubscribe = onTopics(spec.refresh_on ?? [], () => void load());
    // runs before the next load and when the component goes away
    onCleanup(() => {
      alive = false;
      if (timer !== undefined) window.clearInterval(timer);
      unsubscribe();
    });
  });
  // nothing has arrived yet: an empty table is not the same as no answer
  const loading = computed(() => data.value === undefined && !error.value);
  return { data, error, loading, reload: () => again() };
}

export const show = (value: unknown, kind?: CellKind): string =>
  formatted(value, kind) ??
  (value === null || value === undefined
    ? "-"
    : typeof value === "object"
      ? JSON.stringify(value)
      : String(value));
