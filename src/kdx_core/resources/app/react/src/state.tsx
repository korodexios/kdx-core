import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { catalog, emptyPrefs, messages as loadMessages, moduleWords, ownWords, prefs as loadPrefs, savePrefs } from "./kdx";
import type { CommandSpec, Manifest, Prefs } from "./kdx";

interface Ctx {
  ready: boolean;
  prefs: Prefs;
  save: (changes: Record<string, unknown>) => Promise<void>;
  commands: CommandSpec[];
  messages: Record<string, string>;
  learn: (manifest: Manifest) => void;
}

const AppState = createContext<Ctx>({
  ready: true,
  prefs: emptyPrefs(),
  save: async () => undefined,
  commands: [],
  messages: ownWords(navigator.languages),
  learn: () => undefined,
});

export const useApp = () => useContext(AppState);

// Translated by the daemon's catalogue, a module's, or src/locales/<language>/app.json; anything
// else is shown as written.
export function useT(): (text: string) => string {
  const { messages } = useApp();
  return (text) => messages[text] ?? text;
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [prefs, setPrefs] = useState<Prefs>(emptyPrefs());
  const [commands, setCommands] = useState<CommandSpec[]>([]);
  const [daemon, setDaemon] = useState<Record<string, string>>({});
  const [manifest, learn] = useState<Manifest | null>(null);
  const [languages, setLanguages] = useState(navigator.languages); // the browser's, until the daemon says its own
  const [ready, setReady] = useState(false);

  // Forms read the remembered values once, when they mount: wait until both answers are in.
  useEffect(() => {
    const prefsLoaded = loadPrefs().then(setPrefs).catch(() => undefined);
    const catalogLoaded = catalog().then(setCommands).catch(() => undefined);
    void Promise.all([prefsLoaded, catalogLoaded]).then(() => setReady(true));
  }, []);

  // the language is the person's saved choice (settings.locale); empty: core.locale when someone
  // set it, else the browser's language - the daemon decides, even before sign-in
  const locale = prefs.settings.locale ?? "";
  useEffect(() => {
    loadMessages(locale).then((found) => {
      setDaemon(found);
      setLanguages([document.documentElement.lang]);
    }).catch(() => undefined);
  }, [locale]);

  const save = useCallback(async (changes: Record<string, unknown>) => {
    setPrefs(await savePrefs(changes));
  }, []);

  const messages = useMemo(
    () => ({ ...moduleWords(manifest), ...daemon, ...ownWords(languages) }),
    [manifest, daemon, languages],
  );
  const value = useMemo(
    () => ({ ready, prefs, save, commands, messages, learn }),
    [ready, prefs, save, commands, messages],
  );
  return <AppState.Provider value={value}>{children}</AppState.Provider>;
}
