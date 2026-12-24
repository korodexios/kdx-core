// The words t() reads beside the daemon's own: those of the project's modules, which the manifest
// carries, and those of this app, from src/locales/<language>/app.json ({"text": "translation"}).
export type Words = Record<string, string>;

const FILES = import.meta.glob<Words>("../locales/*/app.json", { eager: true, import: "default" });

/** The app's words in the first of *languages* it has; English is how the texts are written. */
export function ownWords(languages: readonly string[], files: Record<string, Words> = FILES): Words {
  for (const language of languages) {
    const base = language.split(/[-_]/)[0]!.toLowerCase();
    const found = files[`../locales/${language}/app.json`] ?? files[`../locales/${base}/app.json`];
    if (found) return found;
    if (base === "en") return {};
  }
  return {};
}

/** The words of every module of the project, in the language the manifest was asked for. */
export const moduleWords = (manifest: { modules: { messages?: Words }[] } | null): Words =>
  Object.assign({}, ...(manifest?.modules ?? []).map((module) => module.messages ?? {})) as Words;
