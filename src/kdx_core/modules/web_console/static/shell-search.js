// What the panel type "search" (kernel/ui_search.py) adds to the reader (shell-reader.js): the question
// that is asked while a person writes, and its words marked in the results. Case and accents do not
// matter. The templates do the same in src/kdx/search.ts.
"use strict";

(window.kdxShellParts = window.kdxShellParts || []).push((K) => {
  const PAUSE = 250; // ms after the last letter
  const asked = new Map(); // "<area>/<panel>" -> the question, for the way back from another area
  const fold = (text) => text.normalize("NFD").replace(/[\u0300-\u036f]+/gu, "").toLowerCase();

  const nameOf = (reader) => `${reader.area.id}/${reader.panel.id}`;
  const questionOf = (reader) => reader.filter.value.trim();
  const sourceOf = (reader) => `${reader.panel.source}${reader.panel.source.includes("?") ? "&" : "?"}q=${encodeURIComponent(questionOf(reader))}`;

  // the field is the screen's own: *ask* reads the list again
  function field(reader, ask) {
    let waiting = 0;
    reader.filter.placeholder = K.t("What do you look for?");
    reader.filter.setAttribute("aria-label", K.t("What do you look for?"));
    reader.filter.value = asked.get(nameOf(reader)) || "";
    reader.filter.addEventListener("input", () => {
      asked.set(nameOf(reader), reader.filter.value);
      clearTimeout(waiting);
      waiting = setTimeout(ask, PAUSE);
    });
    reader.filter.addEventListener("keydown", (event) => { if (event.key === "Enter") { clearTimeout(waiting); ask(); } });
  }

  // which letters of *text* belong to a word of *question*
  function places(text, question) {
    const at = [];
    const folded = [...text].map((letter, index) => { const plain = fold(letter); for (let i = 0; i < plain.length; i += 1) at.push(index); return plain; }).join("");
    const letters = new Set();
    fold(question).split(/\s+/).filter(Boolean).forEach((word) => {
      for (let i = folded.indexOf(word); i >= 0; i = folded.indexOf(word, i + word.length)) for (let j = i; j < i + word.length; j += 1) letters.add(at[j]);
    });
    return letters;
  }

  // *text* as nodes, the words of the question in <mark>
  function marked(text, question) {
    const found = places(text, question);
    if (!found.size) return [text];
    const nodes = [];
    let run = "";
    let inside = false;
    const close = () => { if (run) nodes.push(inside ? K.el("mark", { plain: run }) : run); run = ""; };
    [...text].forEach((letter, index) => { if (found.has(index) !== inside) { close(); inside = !inside; } run += letter; });
    close();
    return nodes;
  }

  K.search = { field, marked, questionOf, sourceOf };
});
