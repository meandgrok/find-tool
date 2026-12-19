// FIND markdown preview tests: node --test tests  (renderer escaping + selection -> markdown mapping)
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const M = require(path.join(__dirname, "..", "rom", "md.js"));

// ---- a tiny DOM for the renderer's own (well-formed) output: elements, text, attributes ----
const VOID = new Set(["br", "hr", "img", "input"]);
const ENT = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'" };
const dec = (s) => s.replace(/&(amp|lt|gt|quot|#39);/g, (m) => ENT[m]);
function el(name, attrs, parent) {
  return { nodeType: 1, nodeName: name.toUpperCase(), attrs, childNodes: [], parentNode: parent,
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; } };
}
function parse(html) {
  const root = el("div", {}, null);
  let cur = root;
  const re = /<\/([a-z0-9]+)>|<([a-z0-9]+)((?:\s+[a-z-]+(?:="[^"]*")?)*)\s*>|([^<]+)/gi;
  let m;
  while ((m = re.exec(html))) {
    if (m[1]) { cur = cur.parentNode; continue; }
    if (m[2]) {
      const attrs = {};
      (m[3] || "").replace(/([a-z-]+)(?:="([^"]*)")?/gi, (_, k, v) => { attrs[k] = v == null ? "" : dec(v); });
      const e = el(m[2], attrs, cur);
      cur.childNodes.push(e);
      if (!VOID.has(m[2].toLowerCase())) cur = e;
      continue;
    }
    cur.childNodes.push({ nodeType: 3, data: dec(m[4]), parentNode: cur });
  }
  return root.childNodes[0];
}
// select [from, to) of the rendered text (text nodes in order); elements with no text are hit when inside
function selector(root, from, to) {
  const pos = new Map();
  let at = 0;
  (function walk(n) {
    for (const c of n.childNodes) {
      if (c.nodeType === 3) { pos.set(c, at); at += c.data.length; }
      else { pos.set(c, at); walk(c); }
    }
  })(root);
  return {
    text: null,
    slice(t) { const s = pos.get(t), a = Math.max(from, s) - s, b = Math.min(to, s + t.data.length) - s; return a < b ? [a, b] : null; },
    hit(e) { const s = pos.get(e); return s > from && s < to; },
  };
}
function plain(root) { let s = ""; (function w(n) { for (const c of n.childNodes) c.nodeType === 3 ? (s += c.data) : w(c); })(root); return s; }
function copy(src, pick, occurrence = 0, upto) {
  const r = M.render(src, { asset: (p) => "api/asset?p=" + encodeURIComponent(p) });
  const root = parse(r.html), text = plain(root);
  let from = -1;
  for (let k = 0; k <= occurrence; k++) from = text.indexOf(pick, from + 1);
  assert.ok(from >= 0, "selection text not found: " + pick);
  const to = upto ? text.indexOf(upto, from) + upto.length : from + pick.length;
  return M.toMarkdown(root, r.blocks, selector(root, from, to));
}

// ---------------------------------------------------------------- escaping
test("no raw HTML passes through", () => {
  const evil = '<script>alert(1)</script> <img src=x onerror="alert(2)"> <a href="javascript:alert(3)">x</a> <style>*{}</style>';
  const h = M.render(evil + "\n\n# t <b>x</b>\n\n- <iframe src=//e>").html;
  assert.ok(!/<(script|img|a|style|iframe|b)[\s>]/i.test(h.replace(/<img src="api[^>]*>/g, "")), h);
  assert.ok(h.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
  const ok = new Set(["DIV", "H1", "P", "UL", "LI", "BR"]);
  (function walk(n) {
    for (const c of n.childNodes) {
      if (c.nodeType !== 1) continue;
      assert.ok(ok.has(c.nodeName), "unexpected element " + c.nodeName);
      assert.ok(!Object.keys(c.attrs).some((k) => /^on/i.test(k) || k === "style"), "no handler/style attributes");
      walk(c);
    }
  })(parse(h));
});

test("only safe link and image targets", () => {
  const h = M.render('[a](javascript:alert(1)) [b](JaVaScRiPt:x) [c](data:text/html,x) [d](vbscript:x) [e](https://ok.x/p?q=1&r=2) [f](mailto:k@x.y)\n\n' +
    '![i](javascript:alert(1)) ![j](https://remote.x/pic.png) ![k](sub/pic.png "tq")', { asset: (p) => "api/asset?p=" + encodeURIComponent(p) }).html;
  assert.ok(!/href="(javascript|data|vbscript)/i.test(h), h);
  assert.ok(!/src="(javascript|https?:)/i.test(h), "remote images are never loaded: " + h);
  assert.ok(h.includes('href="https://ok.x/p?q=1&amp;r=2"'));
  assert.ok(h.includes('href="mailto:k@x.y"'));
  assert.ok(h.includes('src="api/asset?p=sub%2Fpic.png"'));
});

test("attribute values cannot break out", () => {
  const h = M.render('[x](https://a.b/"onmouseover="alert(1) "t\'x") [[a" onclick="b]]').html;
  assert.ok(!/"\s*onmouseover=|"\s*onclick=/.test(h), h);
});

test("code keeps its characters and stays code", () => {
  const h = M.render("```html\n<b>&amp;</b>\n```\nuse `<i>` here").html;
  assert.ok(h.includes("<code>&lt;b&gt;&amp;amp;&lt;/b&gt;</code>"), h);
  assert.ok(h.includes("<code data-o=\"`\" data-c=\"`\">&lt;i&gt;</code>"), h);
});

test("the light markdown set renders", () => {
  const h = M.render("# H1\n### H3\n**b** *i* _j_ ~~s~~ `c`\n\n- one\n  - two\n1. first\n\n> q\n\n---\n\n| a | b |\n|:-|-:|\n| 1 | 2 |").html;
  for (const want of ["<h1", "<h3", "<strong", "<em", "<del", "<code", "<ul", "<ol", "<blockquote", "<hr", "<table", "<td>2</td>", 'class="d1"']) {
    assert.ok(h.includes(want), want + " in " + h);
  }
  assert.ok(!M.render("snake_case_name and file_v2_final").html.includes("<em"), "no emphasis inside words / arithmetic");
});

test("sky: layout tags drop out, links and images come through", () => {
  const h = M.render('<wrapper wide #top>\nThe moon. <outlink: https://x.y "silver link">\n<img: art/moon.png "moon">\n</>', { sky: true, asset: (p) => "A/" + p }).html;
  assert.ok(!h.includes("wrapper") && !h.includes("&lt;/&gt;"), h);
  assert.ok(h.includes('href="https://x.y"') && h.includes(">silver link</a>"), h);
  assert.ok(h.includes('src="A/art/moon.png"'), h);
});

// ---------------------------------------------------------------- copy mapping
const DOC = [
  "# Garden **Notes**",
  "",
  "Some **bold words** and `inline code` with a [link](https://x.y/z) and \\*stars\\*.",
  "Second line of the same paragraph.",
  "",
  "- first item with *em*",
  "- second item",
  "",
  "> quoted *line*",
  "",
  "```py",
  "print('hi')",
  "```",
].join("\n");

test("partial line: just the selected words, inline markdown kept, no block prefix", () => {
  assert.equal(copy(DOC, "me bold words and inline co"), "me **bold words** and `inline co`");
  assert.equal(copy(DOC, "old wor"), "**old wor**");
  assert.equal(copy(DOC, "a link and *st"), "a [link](https://x.y/z) and \\*st");
  assert.equal(copy(DOC, "item with em"), "item with *em*");
  assert.equal(copy(DOC, "Notes"), "**Notes**");
  assert.equal(copy(DOC, "quoted"), "quoted");
  assert.equal(copy(DOC, "print"), "print");
});

test("one line of a two-line paragraph copies as that line", () => {
  assert.equal(copy(DOC, "Second line of the same paragraph."), "Second line of the same paragraph.");
  assert.equal(copy(DOC, "Some ", 0, "\\*stars\\*.".replace(/\\/g, "")), "Some **bold words** and `inline code` with a [link](https://x.y/z) and \\*stars\\*.");
});

test("whole block or several blocks: prefixes and exact source", () => {
  assert.equal(copy(DOC, "Garden Notes"), "# Garden **Notes**");
  assert.equal(copy(DOC, "first item with em", 0, "second item"), "- first item with *em*\n- second item");
  assert.equal(copy(DOC, "paragraph.", 0, "first it"), "paragraph.\n\n- first it");
  assert.equal(copy(DOC, "line", 2, "pri"), "> *line*\n\n```py\npri\n```");
  assert.equal(copy(DOC, "quoted line", 0, "print('hi')"), "> quoted *line*\n\n```py\nprint('hi')\n```");
});

test("nothing selected inside the preview: leave the browser alone", () => {
  const r = M.render("a b");
  const root = parse(r.html);
  assert.equal(M.toMarkdown(root, r.blocks, { slice: () => null, hit: () => false }), null);
});

test("markdown sniffing for .txt", () => {
  assert.ok(M.looksMarkdown("# Title\n\nbody"));
  assert.ok(M.looksMarkdown("see [x](https://y.z)"));
  assert.ok(!M.looksMarkdown("just a plain note\nwith two lines - and a dash"));
});

test("a selection starting at a line break does not copy a stray newline", () => {
  assert.equal(copy("one line\nnext **line** here", "next line"), "next **line**");
  const r = M.render("aa\nbb");
  const root = parse(r.html);
  // select from the end of "aa" (before the <br>) to the end of "bb"
  assert.equal(M.toMarkdown(root, r.blocks, selector(root, 2, 4)), "bb");
});
