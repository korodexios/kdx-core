import { reactive } from "vue";

import { catalog, emptyPrefs, messages, moduleWords, ownWords, prefs, savePrefs } from "./kdx";
import type { CommandSpec, Manifest, Prefs } from "./kdx";

// One store for the whole app: the person's saved choices, the command catalogue and the
// translated texts. Forms read the remembered values once, so 'ready' waits for both.
export const store = reactive({
  ready: false,
  prefs: emptyPrefs() as Prefs,
  commands: [] as CommandSpec[],
  messages: ownWords(navigator.languages), // this app's words are here before the daemon answers
});

export async function loadState(): Promise<void> {
  store.ready = false;
  await Promise.all([
    prefs().then((loaded) => (store.prefs = loaded)).catch(() => undefined),
    catalog().then((loaded) => (store.commands = loaded)).catch(() => undefined),
  ]);
  store.ready = true;
}

let daemon: Record<string, string> = {};
let modules: Record<string, string> = {};
let languages = navigator.languages; // the browser's, until the daemon says which one it speaks
const mix = () => (store.messages = { ...modules, ...daemon, ...ownWords(languages) });

export async function loadMessages(locale: string): Promise<void> {
  await messages(locale).then((found) => {
    daemon = found;
    languages = [document.documentElement.lang];
  }).catch(() => undefined);
  mix();
}

// the words of the project's modules come with the manifest
export function learn(manifest: Manifest): void {
  modules = moduleWords(manifest);
  mix();
}

export async function save(changes: Record<string, unknown>): Promise<void> {
  store.prefs = await savePrefs(changes);
}

// Translated by the daemon's catalogue, a module's, or src/locales/<language>/app.json; anything
// else is shown as written.
export const t = (text: string): string => store.messages[text] ?? text;
