// The shapes of the UI contract (GET /api/v1/ui/manifest, /api/v1/ui/prefs, /api/v1/ui/catalog).
// 'kdx ui types' writes the route list of the live daemon to schema.ts beside this file.
import type { StateChoice } from "./counts";

export type PanelType =
  | "table"
  | "keyvalue"
  | "log"
  | "text"
  | "form"
  | "actions"
  | "settings"
  | "embed"
  | "overview"
  | "run"
  | "reader"
  | "pages"
  | "search";
export type CellKind = "text" | "chip" | "bytes" | "duration" | "time" | "link" | "code" | "media" | "bar" | "dots" | "markdown";
export type Scalar = string | number | boolean;

export interface ButtonSpec {
  id: string;
  label: string;
  command: string;
  args: Record<string, Scalar>;
  confirm: boolean;
  danger: boolean;
  /** On a table row: the rows it belongs to, by column and the values it may hold. */
  when?: Record<string, string[]>;
  /** On a table row: open the command's form, filled from the row, with `fields` as in a form panel. */
  form?: boolean;
  fields?: PanelSpec["fields"];
  /** On a table row: the argument that is asked for on the spot and sent as a secret. */
  secret?: string;
}

/** One answer in the bar of a reader; `args` and `when` read the columns of the open item. */
export interface ReaderAction extends ButtonSpec {
  when?: Record<string, string[]>;
  form?: boolean;
  fields?: PanelSpec["fields"];
  /** The question before it runs, and the sentence after. */
  ask?: string;
  done?: string | Record<string, string>; // one sentence, or one per result code by its name
}

export interface ColumnSpec {
  key: string;
  label: string;
  kind?: CellKind;
  states?: Record<string, State>;
  scale?: [number, number]; // of a "bar" or "dots" column, from its rows (charts.ts)
}

/** A table's `status`: the column with a row's state, the project's words mapped onto the six
 * states, and the column with a time for "longest waiting". */
export interface StatusSpec {
  column: string;
  map?: Record<string, State>;
  since?: string;
}

export interface PanelSpec {
  id: string;
  type: PanelType;
  title: string;
  help: string;
  refresh: number;
  /** Bus event name prefixes that make the panel load again ("queue.", "player.track"). */
  refresh_on?: string[];
  dock?: "bottom";
  /** The area a panel on Home comes from (core.ui.console_home). */
  from?: string;
  /** run: the commands behind "Cancel" and "Try again from here"; {id} and {step} name the job. */
  cancel?: { command: string; args: Record<string, Scalar> };
  retry?: { command: string; args: Record<string, Scalar> };
  locked?: boolean;
  source?: string;
  path?: string;
  columns?: ColumnSpec[];
  actions?: ButtonSpec[];
  text?: string;
  command?: string;
  args?: Record<string, Scalar>;
  /** form: how a field is asked for; kind "password" makes it a secret. */
  fields?: Record<string, { kind?: string; label?: string; rows?: number; hidden?: boolean }>;
  buttons?: ButtonSpec[];
  /** embed: a path of a static mount on this daemon, and the frame height in pixels, or "fill" for the whole screen. */
  src?: string;
  height?: number | "fill";
  /** reader: the column each part of a row is read from, the text of one item, the sentence of an empty list. */
  item?: Partial<Record<"key" | "title" | "note" | "by" | "at" | "state" | "parent", string>> & { states?: Record<string, State> };
  empty?: string;
  /** settings: the module or config group the panel edits. */
  module?: string;
  group?: string;
  /** The same screen from a terminal ("kdx queue list"), shown under the panel. */
  terminal?: string;
  /** Panels with one heading are listed together in the side list. */
  heading?: string;
  /** A route that answers a count per state ({ "waiting": 3 }): the panel's bubbles. */
  counts?: string;
  /** table: which column holds a row's state (chip, View menu colour and sort). */
  status?: StatusSpec;
  /** table, keyvalue: field names or globs folded under "Technical details", and kept in view. */
  technical?: string[];
  show?: string[];
  /** table: the route with one row's whole record ({column} is filled from the row), behind "Details". */
  detail?: { source: string; path: string; kind?: "text" | "markdown"; kinds?: Record<string, CellKind>; technical?: string[]; show?: string[] };
}

/** A Home card ([[ui.cards]]): one value from a route; a click opens the panel 'opens'. */
export interface CardSpec {
  id: string;
  label: string;
  source: string;
  path: string;
  kind?: "number" | "bytes" | "duration" | "time";
  states?: Record<string, State>;
  /** [">=", "3", "waiting"]: the first range that holds, when no exact value does. */
  ranges?: [string, string | number, State][];
  opens?: string;
}

export interface ModuleSpec {
  module: string;
  title: string;
  icon: string;
  order: number;
  panels: PanelSpec[];
  /** One line: what the area is for (Home, Help). */
  help?: string;
  /** The module's own words ([ui] i18n) in the language asked for; t() reads them. */
  messages?: Record<string, string>;
  position?: "top" | "bottom";
  cards?: CardSpec[];
  /** A route that answers a count per state: the area's bubble on the ribbon. */
  counts?: string;
}

export interface Manifest {
  version: number;
  locale: string;
  modules: ModuleSpec[];
  issues: { module: string; panel?: string; message: string }[];
  /** How many menus the project wants (core.ui.frame, core.ui.side_list). */
  frame?: Frame;
  /** The panel Home opens with, "area/panel" (core.ui.console_home). */
  console_home?: string;
  /** Field names folded under "Technical details" everywhere, and "area/panel:field" kept in view. */
  technical_fields?: { patterns: string[]; show: string[] };
}

export interface Frame {
  kind: "two" | "one" | "tabs" | "none";
  side_list: "auto" | "always";
}

export interface Overlay {
  label?: string;
  hidden?: boolean;
  order?: number;
}

export interface Prefs {
  nav: Record<string, Overlay>;
  panels: Record<string, Overlay>;
  values: Record<string, Record<string, Scalar>>;
  defaults: Record<string, Record<string, Scalar>>;
  settings: {
    last_tab?: string;
    locale?: string;
    theme?: string;
    accent?: string;
    density?: string;
    font_size?: string;
    start_area?: string;
    /** "shown": technical details are never folded. */
    technical?: string;
    states?: StateChoice;
  };
  /** The window shape the built-in shell keeps; the app reads ribbon, favorites and area. */
  layout: { ribbon?: "icons" | "labels"; side_list?: "auto" | "always"; favorites?: string[]; area?: string; [key: string]: unknown };
}

export interface CliArgSpec {
  dest: string;
  flags: string[];
  positional: boolean;
  kind: string;
  action: string | null;
  nargs: string | number | null;
  choices: string[];
  default: unknown;
  required: boolean;
  help: string;
  /** A password or a key: masked, sent in the request body, never saved or shown. */
  secret?: boolean;
}

export interface CommandSpec {
  path: string;
  help: string;
  module: string;
  remote: boolean;
  danger: boolean;
  role: string;
  args: CliArgSpec[];
}

export interface Status {
  app: { name?: string; state: string; version?: string; uptime_seconds?: number };
  modules: {
    total: number;
    by_state?: Record<string, number>;
    modules?: { name: string; description?: string; state?: string; error?: string }[];
  };
}

export interface Me {
  name: string;
  role: string;
  /** Whether this person may see the console (core.ui.console_role) and its routes. */
  console?: boolean;
}

export const emptyPrefs = (): Prefs => ({
  nav: {},
  panels: {},
  values: {},
  defaults: {},
  settings: {},
  layout: {},
});

/** The status words of the console, most severe first; a state is shown with an icon or text too. */
export type State = "error" | "waiting" | "warning" | "running" | "ok" | "done";
export const STATE_ORDER: State[] = ["error", "waiting", "warning", "running", "ok", "done"];
export type Counts = Partial<Record<State, number>>;

/** GET /api/v1/ui/sign-in: what the sign-in page may offer. It holds no secret and no user name. */
export interface SignInInfo {
  methods: string[];
  setup_needed: boolean;
  setup_needs_code: boolean;
  secure: boolean;
  local: boolean;
  public_url: string;
  strict_refuses_http: boolean;
}
