import { expect, test } from "vitest";

import { drawMarkdown } from "./reader";

const html = (text: string): string => {
  const box = document.createElement("div");
  box.append(drawMarkdown(text));
  return box.innerHTML;
};

test.each([
  ["# One\n\ntwo\nthree", "<h3>One</h3><p>two three</p>"],
  ["## C#\n### Two ##", "<h4>C#</h4><h5>Two</h5>"],
  ["a **b _c_** `d*e*` ~~f~~", "<p>a <strong>b <em>c</em></strong> <code>d*e*</code> <del>f</del></p>"],
  ["snake_case_name and 2*3*4", "<p>snake_case_name and 2*3*4</p>"],
  ["one  \ntwo", "<p>one<br>two</p>"],
  ["\\*no\\*", "<p>*no*</p>"],
  ["- a\n- b\n  - c\n\nend", "<ul><li><p>a</p></li><li><p>b</p><ul><li><p>c</p></li></ul></li></ul><p>end</p>"],
  ["3. a\n4. b", '<ol start="3"><li><p>a</p></li><li><p>b</p></li></ol>'],
  ["> a\n> > b", "<blockquote><p>a</p><blockquote><p>b</p></blockquote></blockquote>"],
  ["```sh\n# not a heading\n```\n***", '<pre tabindex="0"><code># not a heading</code></pre><hr>'],
  ["text\n- item", "<p>text</p><ul><li><p>item</p></li></ul>"],
])("%j", (text, wanted) => {
  expect(html(text)).toBe(wanted);
});

test("a first heading that repeats the title is left out", () => {
  const box = document.createElement("div");
  box.append(drawMarkdown("# Pumps\n\nThree.\n\n# Pumps", "Pumps"));
  expect(box.innerHTML).toBe("<p>Three.</p><h3>Pumps</h3>");
});

test("a table keeps an escaped bar and scrolls by itself", () => {
  expect(html("| a | b |\n|---|:-:|\n| 1 \\| 2 | **3** |")).toBe(
    '<div class="md-wide" tabindex="0"><table><thead><tr><th>a</th><th>b</th></tr></thead>' +
      "<tbody><tr><td>1 | 2</td><td><strong>3</strong></td></tr></tbody></table></div>",
  );
});

test("a check box shows what is done and cannot be ticked", () => {
  const box = document.createElement("div");
  box.append(drawMarkdown("- [x] done\n- [ ] open"));
  const marks = [...box.querySelectorAll("input")];
  expect(marks.map((mark) => [mark.checked, mark.disabled])).toEqual([[true, true], [false, true]]);
});

test("only web addresses become links, and a picture is not loaded", () => {
  const box = document.createElement("div");
  box.append(
    drawMarkdown(
      "[ok](https://example.org/a) [no](javascript:alert(1)) [file](file:///etc/passwd) ![pic](https://example.org/p.png) see https://example.org/b.",
    ),
  );
  expect([...box.querySelectorAll("a")].map((node) => node.getAttribute("href"))).toEqual([
    "https://example.org/a",
    "https://example.org/p.png",
    "https://example.org/b",
  ]);
  expect(box.querySelectorAll("a[rel='noopener noreferrer'][target=_blank]")).toHaveLength(3);
  expect(box.querySelector("img")).toBeNull();
  expect(box.textContent).toContain("b.");
});

test("HTML in the text stays text", () => {
  const box = document.createElement("div");
  box.append(drawMarkdown('<img src=x onerror="alert(1)"> <script>alert(2)</script>\n\n<b>x</b>'));
  expect(box.querySelector("img, script, b")).toBeNull();
  expect(box.textContent).toContain("<script>alert(2)</script>");
});

const LONG = 64 * 1024;
const fill = (piece: string) => piece.repeat(Math.ceil(LONG / piece.length));
test.each(
  ["*", "**a ", "_a", "[", "[a](", "![", "`", "``a`", "> ", ">", "- ", "  - ", "|", "|-", "a|b\n|-|\n", "#", "# ", "~~", "~~~\n", "\\", "<", "https://", "1. ", "\n", " ", "*a **b ", "[x](y", "a\n", "- [ ] ", "http://a.b/c_d*"],
)("a hostile text of %j is drawn in time", (piece) => {
  const at = performance.now();
  expect(drawMarkdown(fill(piece)).childNodes.length).toBeGreaterThanOrEqual(0);
  expect(performance.now() - at).toBeLessThan(4000);
});

const linked = (text: string, links: Record<string, string>) => {
  const box = document.createElement("div");
  box.append(drawMarkdown(text, "", links));
  return box;
};

test("an address the module named leads to that item, in the same tab", () => {
  const links = { "seal.md": "desk/library/a b/1", Seal: "desk/library" };
  const box = linked("[the **seal**](seal.md) [part](seal.md#size) [[Seal]] [[Seal|this one]]", links);
  const found = [...box.querySelectorAll("a")];
  expect(found.map((node) => [node.getAttribute("href"), node.textContent])).toEqual([
    ["#/desk/library/a%20b%2F1", "the seal"], ["#/desk/library/a%20b%2F1", "part"],
    ["#/desk/library", "Seal"], ["#/desk/library", "this one"],
  ]);
  expect(found.every((node) => !node.target)).toBe(true);
});

test("an address nobody named stays words, also one that every object has", () => {
  const box = linked("[pump](pump.md) [odd](constructor) [[Pump]] [[Pump|here]]", { "seal.md": "desk/library" });
  expect(box.querySelector("a")).toBeNull();
  expect(box.textContent).toBe("pump odd [[Pump]] [[Pump|here]]");
  drawMarkdown("[seal](seal.md)", "", { "seal.md": "desk/library" });
  expect(linked("[seal](seal.md)", {}).querySelector("a")).toBeNull(); // the table of one text is not kept
});
