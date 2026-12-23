import { useEffect, useRef, useState } from "react";
import type { ComponentType } from "react";

import { api, argvFrom, askedIn, dig, lastQuestion, onTopics, runCommand, serveEmbed } from "./kdx";
import type { ButtonSpec, OverviewData, PanelType, RunData } from "./kdx";
import { BUILTIN } from "./builtin";
import type { FrameProps } from "./builtin";
import { Output, show } from "./cells";
import { FormPanel } from "./form";
import { Overview } from "./overview";
import { Run } from "./progress";
import { overrideFor } from "./overrides";
import type { PanelProps } from "./overrides";
import { Reader } from "./reader";
import { useApp, useT } from "./state";
import { RowTable } from "./table";
import { FieldList } from "./technical";

// Load a panel's source once, again every 'refresh' seconds, and again whenever a bus event
// named in 'refresh_on' arrives (one shared event stream for all panels).
function useSource(source: string, path: string, refresh: number, refreshOn: readonly string[] = [], round = 0) {
  const [state, setState] = useState<{ data?: unknown; error?: string }>({});
  const topics = refreshOn.join(" ");
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const payload = await api<unknown>(source);
        if (alive) setState({ data: dig(payload, path) });
      } catch (error) {
        if (alive) setState((old) => ({ data: old.data, error: (error as Error).message }));
      }
    };
    void load();
    const timer = refresh > 0 ? window.setInterval(() => void load(), refresh * 1000) : undefined;
    const unsubscribe = onTopics(topics ? topics.split(" ") : [], () => void load());
    return () => {
      alive = false;
      if (timer !== undefined) window.clearInterval(timer);
      unsubscribe();
    };
  }, [source, path, refresh, topics, round]);
  return state;
}

function TablePanel(props: PanelProps) {
  const { panel } = props;
  const [round, setRound] = useState(0);
  const { data, error } = useSource(panel.source ?? "", panel.path ?? "", panel.refresh, panel.refresh_on, round);
  return <RowTable {...props} data={data} error={error} reload={() => setRound((n) => n + 1)} />;
}

function OverviewPanel({ panel }: PanelProps) {
  const t = useT();
  const { data, error } = useSource(panel.source ?? "", panel.path ?? "", panel.refresh, panel.refresh_on);
  if (error) return <p className="error">{error}</p>;
  return data ? <Overview data={data as OverviewData} /> : <p className="muted">{t("Loading…")}</p>;
}

function RunPanel({ panel }: PanelProps) {
  const t = useT();
  const { data, error } = useSource(panel.source ?? "", panel.path ?? "", panel.refresh, panel.refresh_on);
  if (error) return <p className="error">{error}</p>;
  return data ? <Run data={data as RunData} panel={panel} /> : <p className="muted">{t("Loading…")}</p>;
}

function KeyValuePanel({ module, panel }: PanelProps) {
  const { data, error } = useSource(panel.source ?? "", panel.path ?? "", panel.refresh, panel.refresh_on);
  if (error) return <p className="error">{error}</p>;
  const pairs: [string, unknown][] =
    data && typeof data === "object" ? Object.entries(data) : [["value", data]];
  return <FieldList place={{ area: module, panel: panel.id, technical: panel.technical, show: panel.show }} pairs={pairs} />;
}

function LogPanel({ panel }: PanelProps) {
  const { data, error } = useSource(panel.source ?? "", panel.path ?? "", panel.refresh, panel.refresh_on);
  if (error) return <p className="error">{error}</p>;
  const text = Array.isArray(data) ? data.join("\n") : show(data === undefined ? "" : data);
  return <pre className="terminal">{text}</pre>;
}

function ActionButton({ button }: { button: ButtonSpec }) {
  const t = useT();
  const { commands } = useApp();
  const [armed, setArmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [output, setOutput] = useState("");
  const command = commands.find((item) => item.path === button.command);
  const click = async () => {
    if ((button.confirm || button.danger) && !armed) {
      setArmed(true);
      window.setTimeout(() => setArmed(false), 5000);
      return;
    }
    setArmed(false);
    if (!command || busy) return;
    setBusy(true);
    const result = await runCommand(command.path, argvFrom(command, button.args), setOutput);
    setOutput(result.output);
    setBusy(false);
  };
  return (
    <div>
      <button
        type="button"
        className={button.danger ? "danger" : ""}
        disabled={!command || busy}
        onClick={() => void click()}
      >
        {armed ? t("Click again to run") : button.label}
      </button>
      <div role="status" aria-busy={busy}><Output text={output} /></div>
    </div>
  );
}

function ActionsPanel({ panel }: PanelProps) {
  return (
    <div className="row">
      {(panel.buttons ?? []).map((button) => (
        <ActionButton key={button.id} button={button} />
      ))}
    </div>
  );
}

// A page of a static mount, framed; it gets this app's session by the embed handshake (v1).
function EmbedPanel({ panel }: PanelProps) {
  const frame = useRef<HTMLIFrameElement>(null);
  useEffect(() => (frame.current ? serveEmbed(frame.current) : undefined), []);
  return (
    <iframe
      ref={frame}
      className={panel.height === "fill" ? "embed fill" : "embed"}
      src={panel.src}
      title={panel.title || panel.id}
      sandbox="allow-scripts allow-same-origin allow-forms allow-downloads"
      referrerPolicy="no-referrer"
      style={panel.height === "fill" ? undefined : { height: `${panel.height ?? 360}px` }}
    />
  );
}

function SettingsPanel({ panel }: PanelProps) {
  const t = useT();
  const target = panel.module ? `--module ${panel.module}` : panel.group ? `--group ${panel.group}` : "";
  return (
    <p className="muted">
      {t("Settings are edited in the built-in console or in the terminal:")}{" "}
      <code>kdx config schema {target}</code>
    </p>
  );
}

function ReaderPanel(props: PanelProps) {
  const { panel } = props;
  const [round, setRound] = useState(0);
  const { data, error } = useSource(panel.source ?? "", panel.path ?? "", panel.refresh, panel.refresh_on, round);
  return <Reader {...props} data={data} error={error} reload={() => setRound((n) => n + 1)} Form={FormPanel} />;
}

// the reader whose list answers a question (kernel/ui_search.py)
function SearchPanel(props: PanelProps) {
  const { module, panel } = props;
  const here = `${module}/${panel.id}`;
  const [round, setRound] = useState(0);
  const [question, setQuestion] = useState(() => lastQuestion.get(here) ?? "");
  const { data, error } = useSource(askedIn(panel.source ?? "", question), panel.path ?? "", panel.refresh, panel.refresh_on, round);
  const ask = (next: string) => {
    lastQuestion.set(here, next);
    setQuestion(next);
  };
  return <Reader {...props} data={data} error={error} reload={() => setRound((n) => n + 1)} question={question} ask={ask} Form={FormPanel} />;
}

// Every panel type has a drawing: a type added to the contract fails the type check here.
const GENERIC: Record<PanelType, ComponentType<PanelProps>> = {
  table: TablePanel,
  keyvalue: KeyValuePanel,
  log: LogPanel,
  text: ({ panel }: PanelProps) => <p>{panel.text}</p>,
  form: FormPanel,
  actions: ActionsPanel,
  embed: EmbedPanel,
  settings: SettingsPanel,
  overview: OverviewPanel,
  run: RunPanel,
  reader: ReaderPanel,
  pages: ReaderPanel,
  search: SearchPanel,
};

// The app's own screens (Home, Settings) beside the generic drawing of every panel type.
export function Panel({ module, panel, solo, frame }: PanelProps & { solo?: boolean; frame?: FrameProps }) {
  const t = useT();
  const Custom = overrideFor(module, panel.id);
  const Builtin = BUILTIN[panel.type as string];
  const Component = Custom ?? GENERIC[panel.type];
  return (
    <section className={`card panel${solo ? " solo" : ""}`} data-panel-card={`${module}.${panel.id}`}>
      <h2>{panel.title}</h2>
      {panel.help ? <p className="muted">{panel.help}</p> : null}
      {!Custom && Builtin && frame ? <Builtin {...frame} /> : <Component module={module} panel={panel} />}
      {panel.terminal ? (
        <p className="muted terminal-line">{t("Same in a terminal:")} <code>{panel.terminal}</code></p>
      ) : null}
    </section>
  );
}
