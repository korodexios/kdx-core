// How a table shows a value of a known kind, in the page's language.
import type { CellKind } from "./types";

const UNITS = ["B", "KiB", "MiB", "GiB", "TiB"];

function bytes(value: number): string {
  let left = value;
  let unit = 0;
  while (left >= 1024 && unit < UNITS.length - 1) {
    left /= 1024;
    unit += 1;
  }
  return `${unit ? left.toFixed(1) : left} ${UNITS[unit]}`;
}

function duration(value: number): string {
  const s = Math.round(value);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min ${s % 60} s`;
  return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}

/** The text for *kind*, or null when the value is not that kind (it is then shown as it is). */
export function formatted(value: unknown, kind?: CellKind): string | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  if (kind === "bytes") return bytes(value);
  if (kind === "duration") return duration(value);
  if (kind !== "time") return null;
  if (value <= 0) return "-";
  const at = new Date(value * 1000);
  return Number.isNaN(at.getTime()) ? null : at.toLocaleString(document.documentElement.lang || undefined);
}
