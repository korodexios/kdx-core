import { computed, ref, watchEffect } from "vue";

import { countRoutes, pollCounts } from "./kdx";
import type { AllCounts, Area } from "./kdx";

/** What waits in each area and screen, asked again every 15 seconds while *on*. */
export function useCounts(areas: () => Area[], on: () => boolean) {
  const answers = ref<AllCounts>({});
  const routes = computed(() => (on() ? countRoutes(areas()).join("\n") : ""));
  watchEffect((onCleanup) => {
    if (!routes.value) return;
    const poll = pollCounts(routes.value.split("\n"), (found) => (answers.value = found));
    onCleanup(() => {
      poll.stop();
      answers.value = {}; // nothing the last person saw stays
    });
  });
  return answers;
}
