// Markdown drawn as DOM nodes: kdxMarkdown.draw(text) returns a fragment to put into a page.
//
// Safe for a text nobody has checked: the text only ever becomes text nodes, never HTML; a picture
// is a link with its name, so nothing is loaded from outside; a link is followed only when it is
// http(s), in a new tab without a referrer, or when the module named it (*links*: an address in the
// text -> "area/panel/item" of this console), in the same tab. Time grows with the length of the text and nothing
// else: every search for a closing mark is remembered (seeker), and nesting ends at DEPTH.
//
// Draws headings, paragraphs, lists (nested, with check boxes), quotes, code, tables, rules, bold,
// italic, struck out text, inline code and links. The heading of a page is the page's own, so "#"
// becomes an h3. Used by the console, by the vue and react templates (src/kdx/markdown.js, the
// same file) and by any page of the daemon (/api/v1/ui/markdown.js).
(function (root) {
  "use strict";
  const DEPTH = 6; // lists in quotes in lists: deeper than this is drawn as plain text
  const LONGEST = 400000; // characters; the rest of a longer text follows as it is written
  const COLUMNS = 30; // of a table
  const make = (tag, className) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    return node;
  };

  // ---- inside a line ---------------------------------------------------------------------

  // where *mark* is next, remembered: positions only grow, so the text is read once for each mark
  function seeker(text) {
    const found = new Map();
    return (mark, from) => {
      const known = found.get(mark);
      if (known !== undefined && (known === -1 || known >= from)) return known;
      const at = text.indexOf(mark, from);
      found.set(mark, at);
      return at;
    };
  }

  const WORD = /[\p{L}\p{N}]/u;
  const PUNCTUATION = /[!-/:-@[-`{-~]/;
  const STYLES = [["**", "strong"], ["__", "strong"], ["~~", "del"], ["*", "em"], ["_", "em"]];

  let named = {}; // *links* of the text being drawn

  // the route of an address the module named: "seal.md" or "seal.md#part" -> "#/desk/library/7"
  function screenOf(address) {
    const known = [address, address.split("#", 1)[0]].find((name) => name && Object.hasOwn(named, name));
    if (known === undefined) return "";
    const [area, panel, ...item] = String(named[known]).split("/");
    return `#/${[area, panel, ...(item.length ? [item.join("/")] : [])].map(encodeURIComponent).join("/")}`;
  }

  function link(parent, href, label, depth) {
    const route = screenOf(href);
    if (route) {
      const own = make("a");
      own.href = route;
      inline(own, label || href, depth + 1, true);
      parent.append(own);
      return true;
    }
    let url = null;
    try { url = new URL(href); } catch (error) { /* not an address */ }
    if (!url || !/^https?:$/.test(url.protocol)) return false;
    const node = make("a");
    node.href = url.href;
    node.target = "_blank";
    node.rel = "noopener noreferrer";
    node.referrerPolicy = "no-referrer";
    if (label === null) node.textContent = href; else inline(node, label, depth + 1, true);
    if (!node.textContent.trim()) node.textContent = href;
    parent.append(node);
    return true;
  }

  // text[at] is "[[": [[Name]] or [[Name|label]], read only when *links* holds the name
  function wiki(parent, text, at, seek, depth) {
    const end = seek("]]", at + 2);
    if (end < 0 || end - at > 400) return 0;
    const [name, label] = text.slice(at + 2, end).split("|", 2).map((part) => part.trim());
    return name && screenOf(name) && link(parent, name, label || name, depth) ? end + 2 : 0;
  }

  // text[at] is "[": [label](address "title"); returns where it ends, 0 when it is no link
  function bracket(parent, text, at, seek, depth) {
    const close = seek("](", at + 1);
    const nested = seek("[", at + 1);
    if (close < 0 || (nested > 0 && nested < close)) return 0;
    const end = seek(")", close + 2);
    if (end < 0) return 0;
    const label = text.slice(at + 1, close);
    const address = text.slice(close + 2, end).trim().split(/\s/, 1)[0].replace(/^<|>$/g, "");
    if (!link(parent, address, label, depth)) inline(parent, label, depth + 1, true); // any other address: its words only
    return end + 1;
  }

  // a bare address in the text; the full stop after it is the sentence's
  function bare(parent, text, at) {
    let end = at;
    while (end < text.length && !/[\s<>"']/.test(text[end])) end += 1;
    while (end > at && /[.,;:!?)\]}*_]/.test(text[end - 1])) end -= 1;
    if (end <= at + 8) return 0;
    const address = text.slice(at, end);
    if (!link(parent, address, null, DEPTH)) parent.append(address); // read once, whatever it is
    return end;
  }

  // text[at] starts a mark such as **: the styled part, or 0 when nothing closes it
  function styled(parent, text, at, seek, depth, linked) {
    for (const [mark, tag] of STYLES) {
      if (!text.startsWith(mark, at)) continue;
      const from = at + mark.length;
      const end = seek(mark, from);
      if (end <= from || /\s/.test(text[from]) || /\s/.test(text[end - 1])) return 0;
      // a_name_like_this and 2*3*4 are no emphasis
      if (mark[0] !== "~" && (WORD.test(text[at - 1] || " ") || WORD.test(text[end + mark.length] || " "))) return 0;
      const node = make(tag);
      inline(node, text.slice(from, end), depth + 1, linked);
      parent.append(node);
      return end + mark.length;
    }
    return 0;
  }

  function coded(parent, text, at, seek) {
    let from = at;
    while (text[from] === "`") from += 1;
    const mark = text.slice(at, from);
    const end = mark.length < 4 ? seek(mark, from) : -1;
    if (end < 0) return 0;
    const node = make("code");
    node.textContent = text.slice(from, end).trim() || text.slice(from, end);
    parent.append(node);
    return end + mark.length;
  }

  function inline(parent, text, depth, linked) {
    if (depth > DEPTH) { parent.append(text); return; }
    const seek = seeker(text);
    let plain = "";
    let whole = []; // the finished lines of the text before the next mark
    let at = 0;
    const flush = () => { if (plain || whole.length) parent.append(whole.join("") + plain); plain = ""; whole = []; };
    while (at < text.length) {
      const ch = text[at];
      if (ch === "\\" && PUNCTUATION.test(text[at + 1] || "")) { plain += text[at + 1]; at += 2; continue; }
      if (ch === "\n") {
        const hard = plain.endsWith("  ") || plain.endsWith("\\");
        whole.push((plain.endsWith("\\") ? plain.slice(0, -1) : plain).trimEnd());
        plain = hard ? "" : " ";
        if (hard) { flush(); parent.append(make("br")); }
        at += 1;
        continue;
      }
      let next = 0;
      if (ch === "`" || ch === "*" || ch === "_" || ch === "~" || ch === "[" || ch === "!" || ch === "h" || ch === "<") {
        const piece = document.createDocumentFragment();
        if (ch === "`") next = coded(piece, text, at, seek);
        else if (ch === "[") next = linked ? 0 : (text[at + 1] === "[" && wiki(piece, text, at, seek, depth)) || bracket(piece, text, at, seek, depth);
        else if (ch === "!") next = !linked && text[at + 1] === "[" ? bracket(piece, text, at + 1, seek, depth) : 0;
        else if (ch === "h" || ch === "<") {
          const from = ch === "<" ? at + 1 : at;
          const address = !linked && /^https?:\/\//.test(text.substr(from, 8)) && !WORD.test(text[from - 1] || " ");
          next = address ? bare(piece, text, from) : 0;
          if (next && ch === "<" && text[next] === ">") next += 1;
        } else next = styled(piece, text, at, seek, depth, linked);
        if (next) { flush(); parent.append(piece); at = next; continue; }
      }
      // a mark that opens nothing is a character; the whole run of it, so "*****" is looked at once
      let end = at + 1;
      if ("`*_~".includes(ch)) while (text[end] === ch) end += 1;
      plain += text.slice(at, end);
      at = end;
    }
    flush();
  }

  // ---- lines -----------------------------------------------------------------------------

  const FENCE = /^ {0,3}(```+|~~~+)/;
  const HEADING = /^ {0,3}(#{1,6})(?:[ \t]+(.*))?$/;
  const RULE = /^ {0,3}(?:(?:- *){3,}|(?:\* *){3,}|(?:_ *){3,})$/;
  const MARKER = /^( *)([-*+]|\d{1,9}[.)])(?:( +)(?=\S)|$)/;
  const QUOTE = /^ {0,3}> ?/;
  const DIVIDER = /^[ |:-]+$/;
  const indentOf = (line) => { let n = 0; while (line[n] === " ") n += 1; return n; };
  const blank = (line) => line.trim() === "";

  function cells(line) {
    const parts = [];
    let cell = "";
    const text = line.trim().replace(/^\|/, "");
    for (let i = 0; i < text.length; i += 1) {
      if (text[i] === "\\" && text[i + 1] === "|") { cell += "|"; i += 1; } else if (text[i] === "|") { parts.push(cell.trim()); cell = ""; } else cell += text[i];
    }
    if (cell.trim()) parts.push(cell.trim());
    return parts.slice(0, COLUMNS);
  }

  const isTable = (lines, at) => lines[at].includes("|") && at + 1 < lines.length && lines[at + 1].includes("-")
    && lines[at + 1].includes("|") && DIVIDER.test(lines[at + 1].trim());

  function table(parent, lines, at) {
    const head = cells(lines[at]);
    const row = (tag, values) => {
      const node = make("tr");
      head.forEach((_, i) => { const cell = make(tag); inline(cell, values[i] || "", 1, false); node.append(cell); });
      return node;
    };
    const node = make("table");
    const top = make("thead");
    const body = make("tbody");
    top.append(row("th", head));
    let i = at + 2;
    for (; i < lines.length && !blank(lines[i]) && lines[i].includes("|"); i += 1) body.append(row("td", cells(lines[i])));
    node.append(top, body);
    const wide = make("div", "md-wide"); // a wide table scrolls by itself, the page does not
    wide.tabIndex = 0;
    wide.append(node);
    parent.append(wide);
    return i;
  }

  function fence(parent, lines, at) {
    const mark = FENCE.exec(lines[at])[1];
    const code = [];
    let i = at + 1;
    for (; i < lines.length; i += 1) {
      const line = lines[i].trim();
      if (line.startsWith(mark) && line.split(mark[0]).join("") === "") break;
      code.push(lines[i]);
    }
    const block = make("pre");
    const inner = make("code");
    inner.textContent = code.join("\n");
    block.tabIndex = 0;
    block.append(inner);
    parent.append(block);
    return i + 1;
  }

  function quote(parent, lines, at, depth) {
    const inside = [];
    let i = at;
    for (; i < lines.length && QUOTE.test(lines[i]); i += 1) inside.push(lines[i].replace(QUOTE, ""));
    const node = make("blockquote");
    blocks(node, inside, depth + 1);
    parent.append(node);
    return i;
  }

  function task(item, lines) {
    const box = /^\[([ xX])\] /.exec(lines[0]);
    if (!box) return;
    lines[0] = lines[0].slice(4);
    const mark = make("input");
    mark.type = "checkbox";
    mark.disabled = true;
    mark.checked = box[1] !== " ";
    item.classList.add("md-task");
    item.append(mark);
  }

  function list(parent, lines, at, depth) {
    const first = MARKER.exec(lines[at]);
    const ordered = /\d/.test(first[2]);
    const node = make(ordered ? "ol" : "ul");
    if (ordered && Number.parseInt(first[2], 10) !== 1) node.start = Number.parseInt(first[2], 10);
    let i = at;
    while (i < lines.length) {
      const marker = MARKER.exec(lines[i]);
      if (!marker || marker[1].length > first[1].length + 1 || marker[1].length < first[1].length
        || /\d/.test(marker[2]) !== ordered || RULE.test(lines[i])) break;
      const inner = marker[1].length + marker[2].length + Math.min((marker[3] || " ").length, 4);
      const inside = [lines[i].slice(inner)];
      for (i += 1; i < lines.length; i += 1) {
        const line = lines[i];
        if (blank(line)) {
          if (i + 1 < lines.length && !blank(lines[i + 1]) && indentOf(lines[i + 1]) > marker[1].length) { inside.push(""); continue; }
          break;
        }
        const indent = indentOf(line);
        if (indent <= marker[1].length && (MARKER.test(line) || starts(lines, i))) break;
        inside.push(line.slice(Math.min(indent, inner)));
      }
      const item = make("li");
      task(item, inside);
      blocks(item, inside, depth + 1);
      node.append(item);
      while (i < lines.length && blank(lines[i]) && i + 1 < lines.length && (blank(lines[i + 1]) || MARKER.test(lines[i + 1]))) i += 1;
    }
    parent.append(node);
    return i;
  }

  // does this line begin something that ends a paragraph?
  const starts = (lines, i) => FENCE.test(lines[i]) || HEADING.test(lines[i]) || RULE.test(lines[i]) || QUOTE.test(lines[i]) || isTable(lines, i);

  function paragraph(parent, lines, at) {
    let i = at + 1;
    while (i < lines.length && !blank(lines[i]) && !starts(lines, i) && !(MARKER.exec(lines[i]) || [])[3]) i += 1;
    const node = make("p");
    inline(node, lines.slice(at, i).map((line) => line.trimStart()).join("\n").trimEnd(), 1, false);
    parent.append(node);
    return i;
  }

  // "Two ##" is "Two"; the # of "C#" belongs to the word
  function unclosed(words) {
    let end = words.length;
    while (words[end - 1] === "#") end -= 1;
    return end < words.length && (end === 0 || words[end - 1] === " ") ? words.slice(0, end).trimEnd() : words;
  }

  function blocks(parent, lines, depth) {
    if (depth > DEPTH) { parent.append(lines.join("\n")); return; }
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (blank(line)) { i += 1; continue; }
      const heading = HEADING.exec(line);
      if (FENCE.test(line)) i = fence(parent, lines, i);
      else if (heading) {
        const node = make(`h${Math.min(6, heading[1].length + 2)}`);
        const words = (heading[2] || "").trimEnd();
        inline(node, unclosed(words), 1, false);
        parent.append(node);
        i += 1;
      } else if (RULE.test(line)) { parent.append(make("hr")); i += 1; }
      else if (QUOTE.test(line)) i = quote(parent, lines, i, depth);
      else if (isTable(lines, i)) i = table(parent, lines, i);
      else if (MARKER.test(line)) i = list(parent, lines, i, depth);
      else i = paragraph(parent, lines, i);
    }
  }

  // *title* stands above the text already: a first heading that repeats it is left out
  function draw(text, title = "", links = null) {
    named = links || {};
    const whole = String(text === null || text === undefined ? "" : text).replace(/\r\n?/g, "\n").replace(/\t/g, "    ");
    const made = document.createDocumentFragment();
    blocks(made, whole.slice(0, LONGEST).split("\n"), 1);
    if (whole.length > LONGEST) {
      const rest = make("pre");
      rest.textContent = whole.slice(LONGEST);
      made.append(rest);
    }
    const first = made.firstElementChild;
    if (title && first && /^H\d$/.test(first.tagName) && first.textContent.trim() === title.trim()) first.remove();
    return made;
  }

  root.kdxMarkdown = { draw };
})(globalThis);
