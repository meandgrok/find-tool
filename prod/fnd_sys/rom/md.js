/* FIND markdown preview (cc.fnd): a small escape-first renderer and a selection -> markdown serializer.
 *
 *   var r = FINDMD.render(text, { sky: false, asset: function (src) { return url or null; } });
 *   el.innerHTML = r.html;                      // every bit of page text is HTML-escaped first
 *   FINDMD.wireCopy(el, r.blocks);              // copying from el puts markdown on the clipboard
 *
 * Mapping for copy: each top-level block carries data-b (its index in r.blocks, the exact source lines),
 * data-p / data-s (its prefix / suffix such as "## ", "- ", "```js\n"), data-g (a blank line came before).
 * Inline formatting carries data-o / data-c (the exact source markers, e.g. "**", "[" + "](url)"); atomic
 * bits (images, wiki links, escapes, sky tags) carry data-md (their exact source). A selection inside one
 * block copies just the selected words with their inline markdown; a selection that covers a whole block or
 * spans several gets block prefixes, and each fully selected block copies as its exact source.
 * No raw HTML passes through. Links: http(s), mailto and #anchors only. Remote images are not loaded.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.FINDMD = factory();
})(this, function () {
  "use strict";

  var ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return ESC[c]; }); }
  function attr(k, v) { return " " + k + '="' + esc(v) + '"'; }

  // ---------------------------------------------------------------- inline
  var LINK_RE = /^\[((?:\\.|[^\]\\])*)\]\(\s*(<[^<>\n]*>|[^\s()<>]+(?:\([^\s()<>]*\)[^\s()<>]*)*)(?:\s+("[^"\n]*"|'[^'\n]*'))?\s*\)/;
  var IMG_RE = /^!\[((?:\\.|[^\]\\])*)\]\(\s*(<[^<>\n]*>|[^\s()<>]+(?:\([^\s()<>]*\)[^\s()<>]*)*)(?:\s+("[^"\n]*"|'[^'\n]*'))?\s*\)/;
  var WIKI_RE = /^\[\[([^\[\]\n|]+)(?:\|([^\[\]\n]+))?\]\]/;
  var AUTO_RE = /^<((?:https?:\/\/|mailto:)[^\s<>]+)>/i;
  var BARE_RE = /^https?:\/\/[^\s<>"'`]*[^\s<>"'`.,;:!?)\]]/i;
  var SKY_LINK_RE = /^<(?:outlink|link|out):\s*([^<>"\s]+)\s*(?:"([^"<>\n]*)")?\s*>/i;
  var SKY_IMG_RE = /^<(?:img|image):\s*([^<>"\s]+)\s*(?:"([^"<>\n]*)")?\s*>/i;
  var PUNCT = /[\\`*_{}\[\]()#+\-.!|~<>"'$^]/;
  var SPECIAL = /[\\`!\[<*_~hH]/;
  function sticky(re) { return new RegExp(re.source.replace(/^\^/, ""), "y" + (re.ignoreCase ? "i" : "")); }
  var Y = {
    code: /(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/y,
    img: sticky(IMG_RE), wiki: sticky(WIKI_RE), link: sticky(LINK_RE), auto: sticky(AUTO_RE), bare: sticky(BARE_RE),
    skyLink: sticky(SKY_LINK_RE), skyImg: sticky(SKY_IMG_RE),
    strong: { "*": /\*\*(?=\S)([\s\S]*?\S)\*\*/y, "_": /__(?=\S)([\s\S]*?\S)__(?![A-Za-z0-9])/y },
    em: { "*": /\*(?=[^\s*])([\s\S]*?[^\s\\])\*(?!\*)/y, "_": /_(?=[^\s_])([\s\S]*?[^\s\\])_(?!_)(?![A-Za-z0-9])/y },
    del: /~~(?=\S)([\s\S]*?\S)~~/y
  };

  function safeHref(u) {
    u = String(u || "").trim().replace(/^<|>$/g, "");
    if (/^(https?:|mailto:)/i.test(u) || /^#[\w\-.:%]*$/.test(u)) return u;
    return null;
  }
  function imgSrc(u, o) {
    u = String(u || "").trim().replace(/^<|>$/g, "");
    if (/^data:image\/(png|jpe?g|gif|webp);base64,[a-z0-9+\/=]+$/i.test(u)) return { url: u };
    if (/^[a-z][a-z0-9+.\-]*:/i.test(u) || /^\/\//.test(u)) return { remote: /^https?:/i.test(u) ? u : null };
    var url = o.asset ? o.asset(u) : null;
    return url ? { url: url } : {};
  }
  function tok(tag, open, close, inner, extra) {
    return "<" + tag + (extra || "") + attr("data-o", open) + attr("data-c", close) + ">" + inner + "</" + tag + ">";
  }
  function image(src, alt, title, whole, o) {
    var s = imgSrc(src, o);
    var md = attr("data-md", whole);
    if (s.url) return "<img" + attr("src", s.url) + attr("alt", alt) + (title ? attr("title", title) : "") + ' loading="lazy"' + md + ">";
    if (s.remote) return '<a class="fnd-md-img"' + attr("href", s.remote) + ' target="_blank" rel="noopener noreferrer"' + md + ">\uD83D\uDDBC " + esc(alt || s.remote) + "</a>";
    return '<span class="fnd-md-img"' + attr("title", src) + md + ">\uD83D\uDDBC " + esc(alt || src) + "</span>";
  }
  function unq(t) { return t ? t.slice(1, -1) : ""; }

  function inline(s, o) {
    var out = "", buf = "", i = 0, n = s.length, m, c, prev;
    function flush() { if (buf) { out += esc(buf); buf = ""; } }
    function at(re) { re.lastIndex = i; return re.exec(s); }
    while (i < n) {
      c = s.charAt(i);
      if (!SPECIAL.test(c)) { buf += c; i++; continue; }
      prev = i ? s.charAt(i - 1) : " ";
      if (c === "\\" && i + 1 < n && PUNCT.test(s.charAt(i + 1))) {
        flush(); out += "<span" + attr("data-md", s.substr(i, 2)) + ">" + esc(s.charAt(i + 1)) + "</span>"; i += 2; continue;
      }
      if (c === "`" && (m = at(Y.code))) {
        flush(); out += tok("code", m[1], m[1], esc(m[2])); i += m[0].length; continue;
      }
      if (c === "!" && s.charAt(i + 1) === "[" && (m = at(Y.img))) {
        flush(); out += image(m[2], m[1].replace(/\\(.)/g, "$1"), unq(m[3]), m[0], o); i += m[0].length; continue;
      }
      if (c === "[" && s.charAt(i + 1) === "[" && (m = at(Y.wiki))) {
        flush();
        out += '<a href="#" class="fnd-md-wiki"' + attr("data-run", m[1].trim()) + attr("title", "search " + m[1].trim()) +
          attr("data-md", m[0]) + ">" + esc((m[2] || m[1]).trim()) + "</a>";
        i += m[0].length; continue;
      }
      if (c === "[" && (m = at(Y.link))) {
        flush();
        var close = m[0].slice(m[1].length + 1), href = safeHref(m[2]), inner = inline(m[1], o);
        var title = unq(m[3]);
        out += href ? tok("a", "[", close, inner, attr("href", href) + (title ? attr("title", title) : "") + ' target="_blank" rel="noopener noreferrer"')
          : tok("span", "[", close, inner, ' class="fnd-md-link"' + attr("title", m[2]));
        i += m[0].length; continue;
      }
      if (c === "<") {
        if ((m = at(Y.auto))) {
          flush(); out += tok("a", "<", ">", esc(m[1]), attr("href", m[1]) + ' target="_blank" rel="noopener noreferrer"'); i += m[0].length; continue;
        }
        if (o.sky && (m = at(Y.skyLink))) {
          flush();
          var h = safeHref(m[1]);
          out += h ? "<a" + attr("href", h) + ' target="_blank" rel="noopener noreferrer"' + attr("data-md", m[0]) + ">" + esc(m[2] || m[1]) + "</a>"
            : "<span class=\"fnd-md-link\"" + attr("title", m[1]) + attr("data-md", m[0]) + ">" + esc(m[2] || m[1]) + "</span>";
          i += m[0].length; continue;
        }
        if (o.sky && (m = at(Y.skyImg))) {
          flush(); out += image(m[1], m[2] || "", "", m[0], o); i += m[0].length; continue;
        }
      }
      if ((c === "*" || c === "_") && !(c === "_" && /[A-Za-z0-9]/.test(prev))) {
        if (s.charAt(i + 1) === c && (m = at(Y.strong[c]))) {
          flush(); out += tok("strong", c + c, c + c, inline(m[1], o)); i += m[0].length; continue;
        }
        if ((m = at(Y.em[c]))) {
          flush(); out += tok("em", c, c, inline(m[1], o)); i += m[0].length; continue;
        }
      }
      if (c === "~" && s.charAt(i + 1) === "~" && (m = at(Y.del))) {
        flush(); out += tok("del", "~~", "~~", inline(m[1], o)); i += m[0].length; continue;
      }
      if ((c === "h" || c === "H") && !/[A-Za-z0-9]/.test(prev) && (m = at(Y.bare))) {
        flush(); out += "<a" + attr("href", m[0]) + ' target="_blank" rel="noopener noreferrer">' + esc(m[0]) + "</a>"; i += m[0].length; continue;
      }
      buf += c; i++;
    }
    flush();
    return out;
  }

  // ---------------------------------------------------------------- blocks
  var FENCE_RE = /^(\s{0,3})(`{3,}|~{3,})\s*([^`\s]*)[^`]*$/;
  var HEAD_RE = /^\s{0,3}(#{1,6})(?:\s+(.*?))?\s*$/;
  var HR_RE = /^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/;
  var QUOTE_RE = /^\s{0,3}>/;
  var ITEM_RE = /^(\s*)([-*+]|\d{1,9}[.)])(\s+)(.*)$/;
  var TSEP_RE = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
  var SKY_LINE_RE = /^\s*(<\/>|<\/?[A-Za-z][\w-]*(?:\s[^<>]*)?>)\s*$/;

  function starts(lines, i, o) {
    var ln = lines[i];
    return FENCE_RE.test(ln) || HEAD_RE.test(ln) && /^\s{0,3}#{1,6}(\s|$)/.test(ln) || HR_RE.test(ln) || QUOTE_RE.test(ln) ||
      ITEM_RE.test(ln) || (ln.indexOf("|") >= 0 && i + 1 < lines.length && TSEP_RE.test(lines[i + 1]) && lines[i + 1].indexOf("-") >= 0) ||
      (o.sky && SKY_LINE_RE.test(ln) && !SKY_LINK_RE.test(ln.trim()) && !SKY_IMG_RE.test(ln.trim()));
  }
  function cells(row) {
    var t = row.trim().replace(/^\|/, "").replace(/\|$/, "");
    var out = [], cur = "", k;
    for (k = 0; k < t.length; k++) {
      if (t.charAt(k) === "\\" && t.charAt(k + 1) === "|") { cur += "\\|"; k++; continue; }
      if (t.charAt(k) === "|") { out.push(cur.trim()); cur = ""; continue; }
      cur += t.charAt(k);
    }
    out.push(cur.trim());
    return out;
  }

  function render(src, o) {
    o = o || {};
    var lines = String(src == null ? "" : src).replace(/\r\n?/g, "\n").split("\n");
    var blocks = [], html = [], i = 0, gap = false, list = null;
    var nested = !!o.nested;
    function battr(srcText, pre, suf) {
      if (nested) return "";
      blocks.push(srcText);
      var a = attr("data-b", blocks.length - 1);
      if (gap && blocks.length > 1) a += ' data-g="1"';
      if (pre) a += attr("data-p", pre);
      if (suf) a += attr("data-s", suf);
      gap = false;
      return a;
    }
    function endList() { if (list) { html.push("</" + list + ">"); list = null; } }

    if (!nested && o.frontMatter !== false && /^---\s*$/.test(lines[0] || "")) {
      for (var j = 1; j < Math.min(lines.length, 400); j++) {
        if (/^(---|\.\.\.)\s*$/.test(lines[j])) {
          var fm = lines.slice(0, j + 1).join("\n");
          html.push('<details class="fnd-md-fm"' + battr(fm) + "><summary>front matter</summary><pre>" + esc(lines.slice(1, j).join("\n")) + "</pre></details>");
          i = j + 1;
          break;
        }
      }
    }
    while (i < lines.length) {
      var ln = lines[i], m;
      if (!ln.trim()) { gap = true; i++; endList(); continue; }
      if ((m = FENCE_RE.exec(ln))) {
        var fch = m[2], body = [], k = i + 1;
        while (k < lines.length && !(new RegExp("^\\s{0,3}" + fch.charAt(0) + "{" + fch.length + ",}\\s*$").test(lines[k]))) { body.push(lines[k]); k++; }
        var whole = lines.slice(i, Math.min(k + 1, lines.length)).join("\n");
        endList();
        html.push('<pre class="fnd-md-code"' + battr(whole, m[2] + m[3] + "\n", k < lines.length ? "\n" + m[2] : "") +
          (m[3] ? attr("data-lang", m[3]) : "") + "><code>" + esc(body.join("\n")) + "</code></pre>");
        i = k + 1; continue;
      }
      if (/^\s{0,3}#{1,6}(\s|$)/.test(ln) && (m = HEAD_RE.exec(ln))) {
        endList();
        var lvl = m[1].length, txt = (m[2] || "").replace(/\s+#+\s*$/, "");
        html.push("<h" + lvl + battr(ln, m[1] + " ") + ">" + inline(txt, o) + "</h" + lvl + ">");
        i++; continue;
      }
      if (HR_RE.test(ln)) { endList(); html.push("<hr" + battr(ln) + ">"); i++; continue; }
      if (o.sky && SKY_LINE_RE.test(ln) && !SKY_LINK_RE.test(ln.trim()) && !SKY_IMG_RE.test(ln.trim())) {
        i++; continue; // sky layout tags (<wrapper ...>, </>) shape the page; the preview shows the words
      }
      if (QUOTE_RE.test(ln)) {
        endList();
        var q = [], qs = i;
        while (i < lines.length && QUOTE_RE.test(lines[i])) { q.push(lines[i].replace(/^\s{0,3}> ?/, "")); i++; }
        var inner = render(q.join("\n"), { nested: true, sky: o.sky, asset: o.asset }).html;
        html.push("<blockquote" + battr(lines.slice(qs, i).join("\n"), "> ") + ">" + inner + "</blockquote>");
        continue;
      }
      if (ln.indexOf("|") >= 0 && i + 1 < lines.length && TSEP_RE.test(lines[i + 1]) && lines[i + 1].indexOf("-") >= 0) {
        endList();
        var ts = i, head = cells(ln), rows = [];
        i += 2;
        while (i < lines.length && lines[i].trim() && lines[i].indexOf("|") >= 0) { rows.push(cells(lines[i])); i++; }
        var t = "<table" + battr(lines.slice(ts, i).join("\n")) + "><thead><tr>" +
          head.map(function (h) { return "<th>" + inline(h, o) + "</th>"; }).join("") + "</tr></thead><tbody>" +
          rows.map(function (r) { return "<tr>" + r.map(function (c) { return "<td>" + inline(c, o) + "</td>"; }).join("") + "</tr>"; }).join("") +
          "</tbody></table>";
        html.push(t);
        continue;
      }
      if ((m = ITEM_RE.exec(ln))) {
        var kind = /\d/.test(m[2]) ? "ol" : "ul";
        if (list !== kind || gap) { endList(); }
        if (!list) { html.push("<" + kind + ' class="fnd-md-list">'); list = kind; }
        var itemLines = [m[4]], ks = i;
        i++;
        while (i < lines.length && lines[i].trim() && !ITEM_RE.test(lines[i]) && !starts(lines, i, o)) { itemLines.push(lines[i].trim()); i++; }
        var depth = Math.min(4, Math.floor(m[1].replace(/\t/g, "  ").length / 2));
        var prefix = m[1] + m[2] + m[3], body2 = itemLines.join("\n"), box = "";
        var tm = /^\[( |x|X)\]\s+/.exec(body2);
        if (tm) { box = '<span class="fnd-md-task"' + attr("data-md", tm[0]) + ">" + (tm[1] === " " ? "\u2610" : "\u2611") + " </span>"; body2 = body2.slice(tm[0].length); }
        var wasGap = gap;
        html.push("<li" + battr(lines.slice(ks, i).join("\n"), prefix) + (depth ? attr("class", "d" + depth) : "") +
          (kind === "ol" ? attr("value", parseInt(m[2], 10)) : "") + ">" + box + inline(body2, o).split("\n").join("<br>") + "</li>");
        void wasGap;
        continue;
      }
      endList();
      var ps = i, para = [];
      while (i < lines.length && lines[i].trim() && (i === ps || !starts(lines, i, o))) { para.push(lines[i]); i++; }
      html.push("<p" + battr(para.join("\n")) + ">" + para.map(function (l) { return inline(l.replace(/^\s+/, ""), o); }).join("<br>") + "</p>");
    }
    endList();
    return { html: (nested ? "" : '<div class="fnd-md">') + html.join("") + (nested ? "" : "</div>"), blocks: blocks };
  }

  // ---------------------------------------------------------------- selection -> markdown
  // sel.slice(textNode) -> [a, b] selected character range or null; sel.hit(el) -> bool for elements with no text.
  var BLOCKY = { P: 1, LI: 1, H1: 1, H2: 1, H3: 1, H4: 1, H5: 1, H6: 1, PRE: 1, BLOCKQUOTE: 1, TABLE: 1, TR: 1, UL: 1, OL: 1, DETAILS: 1, SUMMARY: 1 };
  function tag(n) { return String(n.nodeName || "").toUpperCase(); }
  function texts(n, out) {
    out = out || [];
    for (var c = 0; c < n.childNodes.length; c++) {
      var k = n.childNodes[c];
      if (k.nodeType === 3) out.push(k); else if (k.nodeType === 1) texts(k, out);
    }
    return out;
  }
  function touches(n, sel) {
    if (n.nodeType === 3) return !!sel.slice(n);
    var ts = texts(n);
    for (var k = 0; k < ts.length; k++) if (sel.slice(ts[k])) return true;
    return ts.length ? false : !!sel.hit(n);
  }
  function covered(n, sel) {
    var ts = texts(n).filter(function (t) { return t.data.length; });
    if (!ts.length) return !!sel.hit(n);
    for (var k = 0; k < ts.length; k++) {
      var s = sel.slice(ts[k]);
      if (!s || s[0] > 0 || s[1] < ts[k].data.length) return false;
    }
    return true;
  }
  function inl(n, sel) {
    var out = "", c, k, g;
    for (k = 0; k < n.childNodes.length; k++) {
      c = n.childNodes[k];
      if (c.nodeType === 3) { var s = sel.slice(c); if (s) out += c.data.slice(s[0], s[1]); continue; }
      if (c.nodeType !== 1 || !touches(c, sel)) continue;
      var t = tag(c);
      if (t === "SUMMARY") continue;
      if (t === "BR") { if (out) out += "\n"; continue; }
      if (BLOCKY[t] && out && out.charAt(out.length - 1) !== "\n") out += "\n";
      if (t === "TD" || t === "TH") { if (out && !/[\n|] ?$/.test(out)) out += " | "; }
      if ((g = c.getAttribute("data-md")) != null) { out += g; continue; }
      if ((g = c.getAttribute("data-o")) != null) {
        var inner = inl(c, sel);
        if (inner) out += g + inner + (c.getAttribute("data-c") || "");
        continue;
      }
      out += inl(c, sel);
    }
    return out;
  }
  function blockEls(n, out) {
    out = out || [];
    for (var k = 0; k < n.childNodes.length; k++) {
      var c = n.childNodes[k];
      if (c.nodeType !== 1) continue;
      if (c.getAttribute("data-b") != null) out.push(c); else blockEls(c, out);
    }
    return out;
  }
  function toMarkdown(rootEl, blocks, sel) {
    var touched = blockEls(rootEl).filter(function (b) { return touches(b, sel); });
    if (!touched.length) return null;
    if (touched.length === 1 && !covered(touched[0], sel)) return inl(touched[0], sel).replace(/\n+$/, "");
    var out = "";
    touched.forEach(function (b, k) {
      var piece = covered(b, sel) ? blocks[+b.getAttribute("data-b")]
        : (b.getAttribute("data-p") || "") + inl(b, sel).replace(/\n+$/, "") + (b.getAttribute("data-s") || "");
      if (k) out += b.getAttribute("data-g") ? "\n\n" : "\n";
      out += piece;
    });
    return out;
  }

  // ---------------------------------------------------------------- browser glue
  function rangeSel(r) {
    return {
      slice: function (t) {
        if (!r.intersectsNode(t)) return null;
        var len = t.data.length;
        var a = r.comparePoint(t, 0) >= 0 ? 0 : (t === r.startContainer ? r.startOffset : len);
        var b = r.comparePoint(t, len) <= 0 ? len : (t === r.endContainer ? r.endOffset : 0);
        return a < b ? [a, b] : null;
      },
      hit: function (el) {
        if (!r.intersectsNode(el)) return false;
        var x = document.createRange();
        x.selectNode(el);
        return r.compareBoundaryPoints(Range.START_TO_END, x) > 0 && r.compareBoundaryPoints(Range.END_TO_START, x) < 0;
      }
    };
  }
  function wireCopy(el, blocks) {
    el.addEventListener("copy", function (e) {
      var s = window.getSelection();
      if (!s || !s.rangeCount || s.isCollapsed) return;
      var md = toMarkdown(el, blocks, rangeSel(s.getRangeAt(0)));
      if (md == null || !e.clipboardData) return;
      e.clipboardData.setData("text/plain", md);
      e.preventDefault();
    });
  }
  function looksMarkdown(text) {
    var t = String(text || "").slice(0, 20000);
    var score = 0;
    if (/^#{1,6}\s+\S/m.test(t)) score += 2;
    if (/^\s*([-*+]|\d+[.)])\s+\S/m.test(t)) score += 1;
    if (/\*\*[^*\n]+\*\*|__[^_\n]+__/.test(t)) score += 1;
    if (/^```/m.test(t)) score += 2;
    if (/\[[^\]\n]+\]\([^)\s]+\)/.test(t)) score += 2;
    if (/^>\s/m.test(t)) score += 1;
    return score >= 2;
  }

  return { render: render, inline: inline, toMarkdown: toMarkdown, wireCopy: wireCopy, looksMarkdown: looksMarkdown, esc: esc };
});
