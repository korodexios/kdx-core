// What a table does beyond drawing its cells: small charts in a cell (kind "bar": the number and its
// length beside the others of the column; "dots": single runs on one scale) and sorting by a click
// on a column header (up, down, as declared). The order is this window's only; "What waits first" and
// its like are in the View menu and are remembered (shell-rows.js).
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const { el, tf } = K;
  const DOTS = 60;
  const CHARTS = ["bar", "dots"];

  const numbers = (value) => (Array.isArray(value) ? value : [value]).filter((n) => n !== null && n !== "" && typeof n !== "boolean" && Number.isFinite(Number(n))).map(Number);
  const short = (n) => String(Math.round(n * 1000) / 1000);

  // a chart column learns the scale of its whole column, so its cells can be compared
  function scaled(columns, rows) {
    return columns.map((column) => {
      if (!CHARTS.includes(column.kind)) return column;
      const all = rows.flatMap((row) => numbers(K.dig(row, column.key)));
      return Object.assign({}, column, { low: Math.min(...all), high: Math.max(...all) });
    });
  }

  const place = (n, column) => (column.high > column.low ? ((n - column.low) / (column.high - column.low)) * 100 : 50);

  function cell(column, value) {
    const list = numbers(value);
    if (!list.length) return el("td", { plain: Array.isArray(value) ? "-" : K.fmt(value) });
    if (column.kind === "bar") {
      const fill = el("i");
      fill.style.width = `${column.high > 0 ? Math.max(0, (list[0] / column.high) * 100) : 0}%`;
      return el("td", { class: "cell-chart" }, [el("span", { class: "n", plain: K.fmt(value) }), el("span", { class: "mini-bar", "aria-hidden": "true" }, [fill])]);
    }
    const middle = list.slice().sort((a, b) => a - b)[Math.floor(list.length / 2)];
    const words = tf("{n} runs, {low} to {high}", { n: list.length, low: short(Math.min(...list)), high: short(Math.max(...list)) });
    const line = el("span", { class: "mini-dots", role: "img", "aria-label": words, title: words }, list.slice(-DOTS).map((n) => {
      const dot = el("i");
      dot.style.left = `${place(n, column)}%`;
      return dot;
    }));
    return el("td", { class: "cell-chart" }, [el("span", { class: "n", plain: short(middle) }), line]);
  }

  // ---- sorting by a header ---------------------------------------------------------------------

  const weight = (value) => (Array.isArray(value) ? numbers(value).sort((a, b) => a - b)[Math.floor(numbers(value).length / 2)] : value);
  const empty = (value) => value === null || value === undefined || value === "";

  function compare(a, b) {
    const [x, y] = [Number(a), Number(b)];
    if (Number.isFinite(x) && Number.isFinite(y)) return x - y;
    return String(K.fmt(a)).localeCompare(String(K.fmt(b)), document.documentElement.lang || undefined, { numeric: true, sensitivity: "base" });
  }

  // rows without a value stay last whichever way the column goes
  function sorted(rows, by) {
    if (!by) return rows;
    const keyed = rows.map((row, index) => ({ row, index, value: weight(K.dig(row, by.key)) }));
    keyed.sort((a, b) => Number(empty(a.value)) - Number(empty(b.value)) || (empty(a.value) ? 0 : compare(a.value, b.value) * (by.down ? -1 : 1)) || a.index - b.index);
    return keyed.map((item) => item.row);
  }

  function header(column, by, change) {
    const on = by && by.key === column.key;
    const next = !on ? { key: column.key, down: false } : by.down ? null : { key: column.key, down: true };
    return el("th", { "aria-sort": on ? (by.down ? "descending" : "ascending") : "none" }, [
      column.key ? el("button", { type: "button", class: "sort", "data-sort": column.key, onclick: () => change(next) }, [
        el("span", { text: column.label || column.key }), el("span", { class: "arrow", "aria-hidden": "true", plain: on ? (by.down ? "▾" : "▴") : "" }),
      ]) : el("span", { text: column.label || "" }),
    ]);
  }

  // on a phone the rows are cards and have no header: the same choice is a list above them
  function picker(columns, by, change) {
    const select = el("select", { "aria-label": "Sort rows" }, [el("option", { value: "", text: "Original order" }),
      ...columns.filter((c) => c.key).flatMap((c) => ["▴", "▾"].map((arrow) => el("option", { value: `${arrow}${c.key}`, plain: `${K.t(c.label || c.key)} ${arrow}` })))]);
    select.value = by ? `${by.down ? "▾" : "▴"}${by.key}` : "";
    select.addEventListener("change", () => change(select.value ? { key: select.value.slice(1), down: select.value[0] === "▾" } : null));
    return el("div", { class: "sort-pick" }, [select]);
  }

  K.table = { CHARTS, scaled, cell, sorted, header, picker };
});
