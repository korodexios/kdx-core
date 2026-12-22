import { useEffect, useState } from "react";
import type { ComponentType } from "react";

import { HOME, SETTINGS, applyLook, cardValue, contrast, loadTheme, locales, moveArea, upTime } from "./kdx";
import type { Area, Status, State } from "./kdx";
import { useApp, useT } from "./state";

// The app's own screens: Home (what runs, the person's pinned screens) and Settings
// (Appearance, Menu). They read and write the same /api/v1/ui/prefs as the built-in shell and
// 'kdx ui look|menu', so a choice made in one front end shows in the other.
export interface FrameProps {
  status: Status | null;
  areas: Area[];
  go: (area: string, panel: string) => void;
}

function useSave() {
  const { save } = useApp();
  const [problem, setProblem] = useState("");
  const change = async (changes: Record<string, unknown>) => {
    try {
      await save(changes);
      setProblem("");
      return true;
    } catch (reason) {
      setProblem((reason as Error).message);
      return false;
    }
  };
  return { change, problem };
}

function HomePanel({ status, areas, go }: FrameProps) {
  const t = useT();
  const { prefs } = useApp();
  const running = status?.modules.by_state?.running ?? status?.modules.total ?? 0;
  // pins to areas this app lacks (the shell's own System, say) are skipped
  const favourites = (prefs.layout.favorites ?? []).flatMap((id) => {
    const [areaId, panelId] = id.split("/");
    const area = areas.find((item) => item.id === areaId);
    const panel = area?.panels.find((item) => item.id === panelId);
    return area && panel ? [{ id, area: area.id, panel: panel.id, title: `${area.title} · ${panel.title}` }] : [];
  });
  const modules = areas.filter((area) => !area.builtin);
  // the cards modules declare ([[ui.cards]]): one value each, a click opens the named panel
  const cards = modules.flatMap((area) => (area.cards ?? []).map((card) => ({ area, card, key: `${area.id}.${card.id}` })));
  const [values, setValues] = useState<Record<string, { text: string; state?: State }>>({});
  const cardKeys = cards.map((item) => item.key).join(",");
  useEffect(() => {
    cards.forEach(({ card, key }) => {
      cardValue(card)
        .then((value) => setValues((now) => ({ ...now, [key]: value })))
        .catch(() => setValues((now) => ({ ...now, [key]: { text: "-" } })));
    });
  }, [cardKeys]); // the cards, not each new array that names them
  return (
    <>
      {cards.length ? (
        <>
          <h2>{t("Your modules")}</h2>
          <div className="tiles">
            {cards.map(({ area, card, key }) => {
              const value = values[key];
              const inner = (<><strong>{value?.text ?? "…"}</strong><span className="muted">{card.label}</span></>);
              const state = value?.state ? ` state-${value.state}` : "";
              return card.opens ? (
                <button key={key} type="button" className={`tile${state}`} data-card={key} title={area.title}
                  onClick={() => go(area.id, card.opens ?? "")}>{inner}</button>
              ) : (
                <div key={key} className={`tile${state}`} data-card={key} title={area.title}>{inner}</div>
              );
            })}
          </div>
        </>
      ) : null}
      <div className="tiles">
        <div className="tile"><strong>{running}/{status?.modules.total ?? "-"}</strong><span className="muted">{t("Modules running")}</span></div>
        <div className="tile"><strong>{upTime(status?.app.uptime_seconds) || "-"}</strong><span className="muted">{t("Up for")}</span></div>
        <div className="tile"><strong>{status?.app.version ?? "-"}</strong><span className="muted">{t("Version")}</span></div>
      </div>
      {favourites.length ? (
        <>
          <h2>{t("Favourites")}</h2>
          <div className="links">
            {favourites.map((item) => (
              <button key={item.id} type="button" onClick={() => go(item.area, item.panel)}>{item.title}</button>
            ))}
          </div>
        </>
      ) : null}
      <h2>{t("Areas")}</h2>
      <div className="links">
        {modules.map((area) => (
          <button key={area.id} type="button" title={area.help} onClick={() => go(area.id, "")}>{area.title}</button>
        ))}
      </div>
      {modules.length ? null : <p className="muted">{t("No module declares a [ui] table yet. Add one to a kdx_module.toml.")}</p>}
    </>
  );
}

function AppearancePanel() {
  const t = useT();
  const { prefs } = useApp();
  const { change, problem } = useSave();
  const [themes, setThemes] = useState<string[]>([]);
  const [active, setActive] = useState("");
  const [languages, setLanguages] = useState<string[]>(["en"]);
  const look = prefs.settings;

  useEffect(() => {
    loadTheme().then((answer) => {
      setThemes(answer.themes.map((theme) => theme.name));
      setActive(answer.active);
      applyLook(look); // the theme's tokens came back: the person's look goes over them again
    }).catch(() => undefined);
    locales().then(setLanguages).catch(() => undefined);
  }, []);
  useEffect(() => applyLook(look), [look]);

  const set = async (settings: Record<string, string | null>) => {
    if ((await change({ settings })) && "theme" in settings) {
      await loadTheme().then((answer) => setActive(answer.active)).catch(() => undefined);
    }
    applyLook(look);
  };
  const background = getComputedStyle(document.documentElement).getPropertyValue("--kdx-bg").trim();
  const weak = Boolean(look.accent && /^#[0-9a-f]{6}$/i.test(background) && contrast(look.accent, background) < 3);

  return (
    <>
      <div className="setting">
        <label htmlFor="look-theme">{t("Theme")}</label>
        <select id="look-theme" value={active} onChange={(e) => void set({ theme: e.target.value })}>
          {themes.map((name) => <option key={name} value={name}>{name}</option>)}
        </select>
      </div>
      <div className="setting">
        <label htmlFor="look-accent">{t("Accent colour")}</label>
        <input id="look-accent" type="color" value={look.accent ?? "#5b3fd1"} onChange={(e) => void set({ accent: e.target.value })} />
        <button type="button" disabled={!look.accent} onClick={() => void set({ accent: null })}>{t("Use the theme's colour")}</button>
      </div>
      {weak ? <p className="error" role="status">{t("This colour is hard to see on this theme: at least 3:1 is needed.")}</p> : null}
      <div className="setting">
        <label htmlFor="look-density">{t("Density")}</label>
        <select id="look-density" value={look.density ?? "comfortable"} onChange={(e) => void set({ density: e.target.value === "compact" ? "compact" : null })}>
          <option value="comfortable">{t("Comfortable")}</option>
          <option value="compact">{t("Compact")}</option>
        </select>
      </div>
      <div className="setting">
        <label htmlFor="look-size">{t("Text size")}</label>
        <select id="look-size" value={look.font_size ?? "normal"} onChange={(e) => void set({ font_size: e.target.value === "normal" ? null : e.target.value })}>
          <option value="small">{t("Small")}</option>
          <option value="normal">{t("Normal")}</option>
          <option value="large">{t("Large")}</option>
        </select>
      </div>
      <div className="setting">
        <label htmlFor="look-language">{t("Language")}</label>
        <select id="look-language" value={look.locale ?? ""} onChange={(e) => void set({ locale: e.target.value || null })}>
          <option value="">{t("auto")}</option>
          {languages.map((code) => <option key={code} value={code}>{code}</option>)}
        </select>
      </div>
      <div className="setting">
        <label htmlFor="look-labels">{t("Names beside the icons")}</label>
        <input id="look-labels" type="checkbox" checked={prefs.layout.ribbon !== "icons"}
          onChange={(e) => void change({ layout: { ribbon: e.target.checked ? "labels" : "icons" } })} />
      </div>
      {problem ? <p className="error">{problem}</p> : null}
      <p className="muted">{t("Same in a terminal:")} <code>kdx ui theme set NAME · kdx ui look --accent #5b3fd1 --density compact · kdx locale set sk</code></p>
    </>
  );
}

function MenuPanel({ areas }: FrameProps) {
  const t = useT();
  const { prefs } = useApp();
  const { change, problem } = useSave();
  const shown = new Set(areas.map((area) => area.id));
  const hidden = Object.entries(prefs.nav).filter(([id, own]) => own.hidden && !shown.has(id)).map(([id]) => id);
  const nav = (id: string, field: string, value: unknown) => void change({ nav: { [id]: { [field]: value } } });
  const move = (index: number, step: number) => {
    const order = moveArea(areas, index, step);
    if (order) void change({ nav: order });
  };
  const starts = [[HOME, t("Home")], ["last", t("Where I left off")], ...areas.filter((a) => a.id !== HOME).map((a) => [a.id, a.title])];
  return (
    <>
      <div className="setting">
        <label htmlFor="menu-start">{t("Open on")}</label>
        <select id="menu-start" value={prefs.settings.start_area ?? HOME}
          onChange={(e) => void change({ settings: { start_area: e.target.value === HOME ? null : e.target.value } })}>
          {starts.map(([id, title]) => <option key={id} value={id}>{title}</option>)}
        </select>
      </div>
      {areas.map((area, index) => (
        <div key={area.id} className="menu-row">
          <input type="text" aria-label={`${t("Name for")} ${area.title}`} placeholder={area.title}
            defaultValue={prefs.nav[area.id]?.label ?? ""}
            onBlur={(e) => nav(area.id, "label", e.target.value.trim() || null)} />
          <label><input type="checkbox" checked disabled={area.id === SETTINGS} onChange={() => nav(area.id, "hidden", true)} /> {t("Shown")}</label>
          <button type="button" disabled={index === 0} onClick={() => move(index, -1)}>{t("Up")}</button>
          <button type="button" disabled={index === areas.length - 1} onClick={() => move(index, 1)}>{t("Down")}</button>
        </div>
      ))}
      {hidden.map((id) => (
        <div key={id} className="menu-row">
          <span className="grow">{id}</span>
          <button type="button" onClick={() => nav(id, "hidden", null)}>{t("Show again")}</button>
        </div>
      ))}
      {problem ? <p className="error">{problem}</p> : null}
      <p className="muted">{t("Same in a terminal:")} <code>kdx ui menu --order home,commands --rename commands=Run --hide activity · kdx ui look --start last</code></p>
    </>
  );
}

export const BUILTIN: Record<string, ComponentType<FrameProps>> = {
  home: HomePanel,
  appearance: AppearancePanel,
  menu: MenuPanel,
};
