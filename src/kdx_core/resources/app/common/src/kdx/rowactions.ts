// The buttons of a table row: which rows they belong to, and what the row fills in. A button with
// form = true opens the command's form; what the row knows is filled in and folded away, so a
// person fills only what is left.
import { dig } from "./api";
import { isSecret } from "./argv";
import { say } from "./states";
import type { ButtonSpec, CliArgSpec, ColumnSpec, CommandSpec, PanelSpec, Scalar } from "./types";

const PLACEHOLDER = /\{([^{}]+)\}/g;
// never filled from a row, whatever the catalogue says about the argument
const SECRET_NAME = /(^|[._-])(token|password|passwd|passphrase|secret|credentials?|key)([._-]|$)/i;

const none = (value: unknown): boolean => value === null || value === undefined;

/** Does the button belong to this row? `when` names columns and the values each may hold. */
export const appliesTo = (action: ButtonSpec, row: unknown): boolean =>
  Object.entries(action.when ?? {}).every(([column, values]) => {
    const value = dig(row, column);
    return !none(value) && values.includes(String(value));
  });

/** `{column}` in *template* filled from the row; in an address every value is encoded. */
export const fillRow = (template: string, row: unknown, inAddress = false): string =>
  template.replace(PLACEHOLDER, (_, name: string) => {
    const value = dig(row, name);
    const text = none(value) ? "" : String(value);
    return inAddress ? encodeURIComponent(text) : text;
  });

export const rowArgs = (args: Record<string, Scalar>, row: unknown): Record<string, Scalar> =>
  Object.fromEntries(Object.entries(args).map(([name, value]) => [name, typeof value === "string" ? fillRow(value, row) : value]));

/** The text of a row's first column: what the row is called. */
export const rowTitle = (columns: ColumnSpec[], row: unknown): string => {
  const value = columns[0]?.key ? dig(row, columns[0].key) : undefined;
  return none(value) ? "" : String(value);
};

/** A form opened from a row. */
export interface RowPlan {
  title: string;
  values: Record<string, Scalar>;
  /** The arguments that came from a column: they sit under the form's fold. */
  filled: Set<string>;
}

export function rowPlan(
  action: ButtonSpec, row: unknown, columns: ColumnSpec[], command: CommandSpec | undefined, t: (text: string) => string,
): RowPlan {
  const values: Record<string, Scalar> = {};
  const filled = new Set<string>();
  for (const [dest, template] of Object.entries(action.args)) {
    const names = typeof template === "string" ? [...template.matchAll(PLACEHOLDER)].map((match) => match[1]) : [];
    if (!names.length) {
      values[dest] = template;
      continue;
    }
    const arg = command?.args.find((item) => item.dest === dest);
    if (SECRET_NAME.test(dest) || (arg && isSecret(arg, action.fields))) continue;
    if (names.some((name) => none(dig(row, name)))) continue; // the row does not have it: the person fills it in
    values[dest] = fillRow(String(template), row);
    filled.add(dest);
  }
  const name = rowTitle(columns, row);
  return { values, filled, title: name ? say(t("{action}: {row}"), { action: action.label, row: name }) : action.label };
}

/** Does this argument sit under the form's fold? Filled from the row, hidden by the panel, or --json. */
export function foldsAway(arg: CliArgSpec, fields: PanelSpec["fields"], filled?: Set<string>): boolean {
  const hidden = fields?.[arg.dest]?.hidden;
  return Boolean(filled?.has(arg.dest)) || hidden === true || (arg.dest === "as_json" && hidden !== false);
}

/** The first required argument that is still empty. */
export const missingIn = (command: CommandSpec, values: Record<string, unknown>): CliArgSpec | undefined =>
  command.args.find((arg) => arg.required && arg.kind !== "flag" && String(values[arg.dest] ?? "").trim() === "");
