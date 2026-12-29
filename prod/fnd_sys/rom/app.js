/* FIND (cc.fnd): one search over every source. Read-only.
   Every fetch is relative ("api/...") so the page works standalone and inside the
   ROM Surface relay (/rom/<id>/). The address bar is the saved query. */
(function () {
  "use strict";
  var $ = function (s, el) { return (el || document).querySelector(s); };
  var esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  };
  var TEXT = ["exclude", "tag", "xtag", "cite", "word", "crate", "author", "mod_from", "mod_to", "made_from", "made_to", "ext"];
  var LEGACY_FIELDS = ["creator", "type", "kind"]; // old saved links: these become field rows
  var SELECT = ["match", "sort"];
  // ---------- quoting: the same rules as query.py (quote / split_list / split_eq / unquote) ----------
  function quote(v) {
    v = String(v);
    if (!v || /[,"\\ \t=]/.test(v) || v !== v.trim()) return '"' + v.replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"';
    return v;
  }
  function unquote(raw) {
    var out = "", q = false;
    for (var i = 0; i < raw.length; i++) {
      var c = raw[i];
      if (c === '"') q = !q;
      else if (c === "\\" && q && i + 1 < raw.length) out += raw[++i];
      else out += c;
    }
    return out;
  }
  function splitList(raw, keep) {
    var out = [], cur = "", q = false, s = String(raw || "");
    for (var i = 0; i < s.length; i++) {
      var c = s[i];
      if (c === '"') { q = !q; cur += c; }
      else if (c === "\\" && q && i + 1 < s.length) { cur += c + s[++i]; }
      else if (c === "," && !q) { out.push(cur); cur = ""; }
      else cur += c;
    }
    out.push(cur);
    return out.map(function (x) { return keep ? x.trim() : unquote(x.trim()).trim(); }).filter(Boolean);
  }
  function splitEq(raw) {
    var q = false;
    for (var i = 0; i < raw.length; i++) {
      var c = raw[i];
      if (c === '"') q = !q;
      else if (c === "\\" && q) i++;
      else if (c === "=" && !q) return [unquote(raw.slice(0, i)).trim(), unquote(raw.slice(i + 1)).trim()];
    }
    return [unquote(raw).trim(), ""];
  }
  function term(key, value, neg, label) {
    var lead = neg ? "-" : "";
    if (key === "field") return lead + "field:" + quote(label) + (value ? "=" + quote(value) : "");
    return lead + key + ":" + quote(value);
  }

  var TYPES = ["page", "rosedoc", "skydoc", "note", "chip", "txt", "code", "bank"];
  var q = $("#q"), list = $("#list"), status = $("#status"), view = $("#view");
  var tri = { is: {}, "in": {} }; // value -> 1 include / -1 exclude
  var items = [], sel = -1, devopsPort = 43230, seq = 0, timer = 0, openKey = "", lastTerms = [], curText = "";
  // FND-D: the page asks for PAGE results; Show more raises it by PAGE up to the server's MAX
  var PAGE = 60, MAX = 200, pageLimit = PAGE, moreAsk = false, lastTotal = 0, statusText = "";
  function say(msg, bad) { // the status line keeps the result count and adds a note (role=status reads it out)
    status.innerHTML = esc(statusText) + (statusText ? " · " : "") + (bad ? '<span class="fnd-err">' + esc(msg) + "</span>" : esc(msg));
  }

  function api(path) {
    return fetch(path, { cache: "no-store", credentials: "same-origin" }).then(function (r) {
      return r.json().then(function (j) { if (!r.ok && !j.error) j.error = "HTTP " + r.status; return j; });
    });
  }

  // ---------- tri-state chips (result types, sources) ----------
  function triChip(box, group, value, label, off) {
    var el = document.createElement("label");
    el.textContent = label;
    el.title = off ? "this source is off in sources.yaml" : "click: only these · again: leave these out · again: clear";
    if (off) el.className = "is-off";
    el.addEventListener("click", function () {
      var v = tri[group][value] || 0;
      tri[group][value] = v === 0 ? 1 : (v === 1 ? -1 : 0);
      paintTri(); run(true);
    });
    el.setAttribute("data-v", value); el.setAttribute("data-g", group);
    box.appendChild(el);
  }
  function paintTri() {
    document.querySelectorAll(".fnd-checks [data-v]").forEach(function (el) {
      var v = tri[el.getAttribute("data-g")][el.getAttribute("data-v")] || 0;
      el.classList.toggle("tri-in", v === 1); el.classList.toggle("tri-out", v === -1);
    });
  }
  TYPES.forEach(function (t) { triChip($("#a_is"), "is", t, t); });
  // ---------- sources: switch = on/off (saved on the server), chip body = in:/not in: filter ----------
  var srcTimer = 0, srcBusy = false;
  var SRC_SAY = { on: "", off: "off", missing: "not found", indexing: "indexing\u2026" };
  var sourcesLocked = false;
  function paintSources(j) {
    var box = $("#a_in"), list = j.sources || [];
    sourcesLocked = !!j.locked; // FND-I: a LAN guest searches the sources but cannot switch them for everyone
    box.innerHTML = "";
    list.forEach(function (s) {
      var el = document.createElement("span");
      el.className = "fnd-src is-" + s.state + (sourcesLocked ? " is-locked" : "");
      el.setAttribute("data-v", s.id); el.setAttribute("data-g", "in");
      var sw = document.createElement("button");
      sw.type = "button"; sw.className = "fnd-sw";
      sw.setAttribute("role", "switch"); sw.setAttribute("aria-checked", s.on ? "true" : "false");
      sw.setAttribute("aria-label", s.title + (s.on ? " is on" : " is off") + (sourcesLocked ? " (set on the desk copy)" : ""));
      if (sourcesLocked) sw.setAttribute("aria-disabled", "true");
      sw.title = sourcesLocked ? (s.on ? "On" : "Off") + " \u00b7 sources are set on the desk copy of FIND"
        : s.on ? "On \u00b7 click to stop searching " + s.title : "Off \u00b7 click to index and search " + s.title;
      sw.addEventListener("click", function (e) { e.stopPropagation(); if (!sourcesLocked) toggleSource(s.id, !s.on, sw); });
      var t = document.createElement("span"); t.className = "fnd-src-t"; t.textContent = s.title;
      var n = document.createElement("span"); n.className = "fnd-src-n";
      var count = s.rows != null ? Number(s.rows).toLocaleString() : "";
      n.textContent = s.state === "on" ? count : (s.state === "indexing" ? SRC_SAY.indexing + (count && count !== "0" ? " " + count : "") : SRC_SAY[s.state] || s.state);
      el.appendChild(sw); el.appendChild(t); el.appendChild(n);
      el.title = s.state === "missing" ? s.title + " \u00b7 folder not found right now; the " + (s.on ? "on" : "off") + " choice is kept and it comes back when the folder does"
        : (s.state === "off" ? s.title + " \u00b7 off, not searched" : s.title + " \u00b7 click: only these \u00b7 again: leave these out \u00b7 again: clear");
      el.addEventListener("click", function () {
        var v = tri["in"][s.id] || 0;
        tri["in"][s.id] = v === 0 ? 1 : (v === 1 ? -1 : 0);
        paintTri(); run(true);
      });
      box.appendChild(el);
    });
    if (sourcesLocked) {
      var lk = document.createElement("span");
      lk.className = "fnd-dim fnd-lock-note";
      lk.textContent = "Sources are set on the desk copy of FIND. You can still search or filter by any of them.";
      box.appendChild(lk);
    }
    var addWrap = $("#addFolderWrap");
    if (addWrap) addWrap.hidden = !!sourcesLocked;
    paintTri();
    var busy = list.some(function (s) { return s.state === "indexing"; });
    if (srcBusy && !busy && q.value.trim()) run(true); // a source just finished indexing: show its hits
    srcBusy = busy;
    clearTimeout(srcTimer);
    if (busy) srcTimer = setTimeout(loadSources, 1200);
  }
  function loadSources() { api("api/sources").then(paintSources, function () {}); }
  (function wireAddFolder() {
    var btn = $("#addFolderBtn"), form = $("#addFolderForm"), cancel = $("#addFolderCancel");
    var pIn = $("#addFolderPath"), nIn = $("#addFolderName");
    if (!btn || !form) return;
    function setOpen(open) {
      form.hidden = !open;
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      if (open && pIn) pIn.focus();
    }
    btn.addEventListener("click", function () { setOpen(form.hidden); });
    if (cancel) cancel.addEventListener("click", function () { setOpen(false); });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var fp = (pIn && pIn.value || "").trim(), fn = (nIn && nIn.value || "").trim();
      if (!fp) return;
      fetch("api/sources/add", {
        method: "POST", credentials: "same-origin", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-FIND": "1" },
        body: JSON.stringify({ path: fp, name: fn })
      }).then(function (r) { return r.json(); }).then(function (j) {
        if (!j.ok) { toast(j.error || "Could not add that folder.", "error"); return; }
        if (pIn) pIn.value = "";
        if (nIn) nIn.value = "";
        setOpen(false);
        if (j.sources) { paintSources(j); srcBusy = true; }
        toast(j.duplicate ? "That folder is already in your sources." : "Folder added to Rosewood.", "info");
        if (q.value.trim()) run(true);
      }, function () { toast("Could not reach fileFIND.", "error"); });
    });
  })();
  function toggleSource(id, on, sw) {
    sw.disabled = true;
    fetch("api/sources/toggle", { method: "POST", credentials: "same-origin", cache: "no-store",
      headers: { "Content-Type": "application/json", "X-FIND": "1" }, body: JSON.stringify({ id: id, on: on }) })
      .then(function (r) { return r.json(); })
      .then(function (j) { if (j.sources) { paintSources(j); srcBusy = true; } run(true); },
            function () { sw.disabled = false; });
  }
  loadSources();

  // ---------- query <-> address bar ----------
  function params() {
    var p = new URLSearchParams();
    if (q.value.trim()) p.set("q", q.value.trim());
    TEXT.concat(SELECT).forEach(function (k) { var el = $("#a_" + k); if (el && el.value.trim()) p.set(k, el.value.trim()); });
    if ($("#a_plain").checked) p.set("plain", "1");
    rows.forEach(function (r) {
      var f = rowParam(r);
      if (f) p.append(r.mode === "not" ? "xfield" : "field", f);
    });
    ["is", "in"].forEach(function (g) {
      var inc = [], exc = [];
      Object.keys(tri[g]).forEach(function (v) { if (tri[g][v] === 1) inc.push(v); else if (tri[g][v] === -1) exc.push(v); });
      if (inc.length) p.set(g, inc.join(","));
      if (exc.length) p.set("x" + g, exc.join(","));
    });
    return p;
  }
  function load(p) {
    q.value = p.get("q") || "";
    if (typeof paintClear === "function") paintClear();
    TEXT.concat(SELECT).forEach(function (k) { var el = $("#a_" + k); if (el) el.value = p.get(k) || ""; });
    $("#a_plain").checked = p.get("plain") === "1";
    clearRows();
    ["field", "xfield"].forEach(function (k) {
      p.getAll(k).forEach(function (v) {
        splitList(v, true).forEach(function (piece) {
          var lv = splitEq(piece);
          if (lv[0]) addRow(lv[0], lv[1], k === "xfield" ? "not" : "");
        });
      });
    });
    LEGACY_FIELDS.forEach(function (k) { splitList(p.get(k) || "").forEach(function (v) { addRow(k, v, ""); }); });
    ["is", "in"].forEach(function (g) {
      tri[g] = {};
      (p.get(g) || "").split(",").forEach(function (v) { if (v) tri[g][v] = 1; });
      (p.get("x" + g) || "").split(",").forEach(function (v) { if (v) tri[g][v] = -1; });
    });
    paintTri();
    openKey = p.get("k") || "";
  }
  function save(p) {
    if (openKey) p.set("k", openKey);
    var s = p.toString();
    history.replaceState(null, "", location.pathname + (s ? "?" + s : ""));
  }


  /* FND_BACKNAV 20261120: in-app history of search query + open preview. Tag clicks,
     thread links and chosen results push a place; Back/Forward restore it without
     using window.history (the address bar still uses replaceState). */
  var nv = (typeof makeNavHist === "function") ? makeNavHist({ cap: 100 }) : null;
  var histForce = false;
  var histBooting = true;
  function mindsetId(raw) {
    var s = String(raw || "").trim().toLowerCase();
    return /^[a-z0-9][a-z0-9-]{0,23}$/.test(s) ? s : "";
  }
  function mindsetNow() {
    try { if (window.__DESK_EMBED && window.__DESK_EMBED.mindset) return mindsetId(window.__DESK_EMBED.mindset); } catch (err) {}
    try { return mindsetId(new URLSearchParams(location.search).get("mindset")); } catch (err) { return ""; }
  }
  var histMind = mindsetNow();
  function histStorageKey(id) { return "fnd.navhist." + (id || histMind || "session"); }
  function histStore() {
    if (!nv) return;
    try { sessionStorage.setItem(histStorageKey(), JSON.stringify(nv.snapshot())); } catch (err) { /* session only */ }
  }
  function histLoad(id) {
    if (!nv) return;
    try {
      var raw = sessionStorage.getItem(histStorageKey(id));
      if (raw) nv.load(JSON.parse(raw));
      else nv.clear();
    } catch (err) { nv.clear(); }
    histPaint();
  }
  function histPaint() {
    var b = $("#navback"), f = $("#navfwd");
    if (b) b.disabled = !(nv && nv.canBack());
    if (f) f.disabled = !(nv && nv.canFwd());
  }
  function searchSig() {
    var p = params();
    p.delete("k");
    return p.toString();
  }
  function placeNow() {
    return {
      search: searchSig(),
      k: openKey || "",
      scroll: view ? view.scrollTop : 0,
      listScroll: list ? list.scrollTop : 0
    };
  }
  function histCaptureScroll() {
    if (!nv || !nv.current()) return;
    var cur = nv.current();
    nv.replace({ search: cur.search, k: cur.k, scroll: view ? view.scrollTop : cur.scroll || 0, listScroll: list ? list.scrollTop : cur.listScroll || 0 });
  }
  function histCommit() {
    if (!nv || nv.isRestoring()) return;
    var place = placeNow();
    var cur = nv.current();
    if (cur && nv.key(cur) !== nv.key(place)) {
      histCaptureScroll();
      place.scroll = 0;
      place.listScroll = 0;
    }
    nv.push(place);
    histPaint();
    histStore();
  }
  function histApply(entry, done) {
    if (!entry) { if (done) done(false); return; }
    try {
      var p = new URLSearchParams(entry.search || "");
      if (entry.k) p.set("k", entry.k); else p.delete("k");
      load(p);
      openKey = entry.k || "";
    } catch (err) { if (done) done(false); return; }
    var my = ++seq;
    paintAsQuery();
    var p2 = params();
    save(p2);
    if (!p2.toString() || (p2.toString() === "k=" + openKey && !openKey)) {
      list.innerHTML = ""; status.textContent = ""; items = []; typed = { q: "", ops: [] }; paintChips();
      closeViewQuiet();
      if (done) done(true);
      return;
    }
    pageLimit = PAGE;
    p2.set("limit", String(PAGE));
    status.textContent = "finding…";
    api("api/search?" + p2.toString()).then(function (j) {
      if (my !== seq) { if (done) done(false); return; }
      if (!j.ok) { status.innerHTML = '<span class="fnd-err">' + esc(j.error || "search failed") + "</span>"; closeViewQuiet(); if (done) done(false); return; }
      devopsPort = j.devops_port || devopsPort;
      typed = { q: p2.get("q") || "", ops: (j.spec && j.spec.ops) || [] };
      paintChips();
      items = j.items || [];
      lastTerms = j.terms || [];
      var extra = j.mode === "plain" ? " · plain DEVOPS" : "";
      lastTotal = j.total || 0;
      statusText = j.total + " result" + (j.total === 1 ? "" : "s") + (j.total > items.length ? " (showing " + items.length + ")" : "") +
        " · " + j.ms + " ms" + extra;
      status.textContent = statusText;
      draw();
      if (list && entry.listScroll) list.scrollTop = entry.listScroll;
      if (entry.k) {
        var i = items.findIndex(function (it) { return keyOf(it) === entry.k; });
        if (i < 0) { closeViewQuiet(); if (done) done(false); return; }
        pick(i, false);
        window.setTimeout(function () {
          if (view && entry.scroll) view.scrollTop = entry.scroll;
          if (done) done(true);
        }, 40);
      } else {
        closeViewQuiet();
        if (done) done(true);
      }
    }, function () { if (my === seq) { status.innerHTML = '<span class="fnd-err">FIND did not answer</span>'; if (done) done(false); } });
  }
  function closeViewQuiet() {
    view.hidden = true;
    openKey = "";
    save(params());
  }
  function histGo(dir) {
    if (!nv || nv.isRestoring()) return;
    if (dir < 0 && !nv.canBack()) return;
    if (dir > 0 && !nv.canFwd()) return;
    histCaptureScroll();
    nv.setRestoring(true);
    function step() {
      var entry = dir < 0 ? nv.back() : nv.forward();
      if (!entry) {
        nv.setRestoring(false);
        histPaint();
        histStore();
        return;
      }
      histApply(entry, function (ok) {
        if (ok) {
          nv.setRestoring(false);
          histPaint();
          histStore();
          return;
        }
        step();
      });
    }
    step();
  }

  // ---------- search ----------
  function hl(text, marks) {
    text = String(text || "");
    if (!marks || !marks.length) return esc(text);
    var out = "", at = 0;
    marks.slice().sort(function (a, b) { return a[0] - b[0]; }).forEach(function (m) {
      if (m[0] < at) return;
      out += esc(text.slice(at, m[0])) + "<mark>" + esc(text.slice(m[0], m[0] + m[1])) + "</mark>";
      at = m[0] + m[1];
    });
    return out + esc(text.slice(at));
  }
  function when(t) {
    if (!t) return "";
    var d = new Date(t * 1000);
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }
  function devopsUrl(href) { return href ? "http://" + location.hostname + ":" + devopsPort + href : ""; }

  function run(now) {
    clearTimeout(timer);
    timer = setTimeout(go, now ? 0 : 220);
  }
  function go() {
    paintAsQuery();
    var p = params();
    save(p);
    if (!p.toString() || (p.toString() === "k=" + openKey)) { list.innerHTML = ""; status.textContent = ""; items = []; typed = { q: "", ops: [] }; paintChips(); return; }
    var my = ++seq, sentQ = p.get("q") || "";
    var more = moreAsk, box = list.parentNode, keepScroll = box.scrollTop, had = items.length;
    moreAsk = false;
    if (!more) pageLimit = PAGE;
    p.set("limit", String(pageLimit));
    status.textContent = "finding…";
    api("api/search?" + p.toString()).then(function (j) {
      if (my !== seq) return;
      if (!j.ok) { status.innerHTML = '<span class="fnd-err">' + esc(j.error || "search failed") + "</span>"; closeViewQuiet(); return; }
      devopsPort = j.devops_port || devopsPort;
      typed = { q: sentQ, ops: (j.spec && j.spec.ops) || [] };
      paintChips();
      items = j.items || [];
      lastTerms = j.terms || [];
      var extra = j.mode === "plain" ? " · plain DEVOPS" : "";
      lastTotal = j.total || 0;
      statusText = j.total + " result" + (j.total === 1 ? "" : "s") + (j.total > items.length ? " (showing " + items.length + ")" : "") +
        " · " + j.ms + " ms" + extra;
      status.textContent = statusText;
      draw();
      if (!items.length && openKey) closeViewQuiet();
      if (more) { // Show more: stay where you were and land on the first new row
        box.scrollTop = keepScroll;
        if (had < items.length) focusRow(had);
      }
      if (openKey) { var i = items.findIndex(function (it) { return keyOf(it) === openKey; }); if (i >= 0) pick(i, false); }
      if (histBooting) {
        histBooting = false;
        if (nv) {
          nv.setRestoring(false);
          if (!nv.current()) histCommit();
          else histPaint();
        }
      } else if (histForce) { histForce = false; histCommit(); }
      else if (nv && !nv.isRestoring()) {
        var cur = nv.current();
        var place = placeNow();
        if (cur && !cur.k && !place.k) {
          nv.replace(place);
          histPaint();
          histStore();
        }
      }
    }, function () { if (my === seq) status.innerHTML = '<span class="fnd-err">FIND did not answer</span>'; });
  }
  function keyOf(it) { var m = /k=([0-9a-f]+)/.exec(it.view || ""); return m ? m[1] : ""; }
  function draw() {
    sel = -1;
    if (!items.length) { list.innerHTML = '<li class="fnd-empty">Nothing found.</li>'; return; }
    var more = "";
    if (lastTotal > items.length) {
      more = items.length < MAX
        ? '<li class="fnd-more"><button type="button" class="fnd-ghost" id="moreBtn">Show more</button> <span class="fnd-dim">' +
          items.length + " of " + lastTotal + " shown</span></li>"
        : '<li class="fnd-more"><span class="fnd-dim">Showing the first ' + items.length + " of " + lastTotal +
          ". Narrow the search to reach the rest: add a word, a #tag or in:source, or use Advanced.</span></li>";
    }
    list.innerHTML = items.map(function (it, i) {
      var tags = (it.tags || []).slice(0, 12).map(function (t) {
        return '<button type="button" class="fnd-tag" data-run="#' + esc(t) + '">#' + esc(t) + "</button>";
      }).join("");
      var subs = (it.subs || []).map(function (s) {
        return "<li><b>" + hl(s.title, s.title_marks) + "</b> · " + hl(s.snippet, s.marks) + "</li>";
      }).join("");
      var meta = [
        '<span class="fnd-kind' + (it.kind === "rosedoc" ? " is-rose" : "") + '">' + esc(kindLabel(it.kind)) + "</span>",
        esc(it.host_title || it.host || ""),
        it.src && it.src !== it.host ? esc(it.src) : "",
        it.modified ? when(it.modified) : "",
        it.crate ? '<button type="button" class="fnd-tag" data-run="crate:' + esc(it.crate.replace(/^crate\./, "")) + '">' + esc(it.crate) + "</button>" : "",
        (it.also || []).length ? "also in " + esc(it.also.join(", ")) : ""
      ].filter(Boolean).join(" · ");
      return '<li class="fnd-item' + (it.kind === "rosedoc" ? " is-rosedoc" : "") + '" data-i="' + i + '" tabindex="0">' +
        '<div class="fnd-title">' + (it.kind === "rosedoc" ? ROSE_IC : "") + '<span class="fnd-title-text">' + hl(it.title, it.title_marks) + "</span></div>" +
        '<div class="fnd-addr">' + esc((it.host_title || it.src_title) ? ("from " + (it.host_title || it.src_title)) : it.address) + (it.where ? " · " + esc(it.where) : "") + "</div>" +
        (it.snippet ? '<div class="fnd-snip">' + hl(it.snippet, it.marks) + "</div>" : "") +
        (subs ? '<ul class="fnd-subs">' + subs + "</ul>" : "") +
        '<div class="fnd-meta">' + meta + " " + tags + "</div></li>";
    }).join("") + more;
  }
  function mark(i) {
    list.querySelectorAll(".fnd-item").forEach(function (el) {
      var on = +el.getAttribute("data-i") === i;
      el.classList.toggle("is-sel", on);
      if (on) el.setAttribute("aria-current", "true"); else el.removeAttribute("aria-current");
    });
    var el = list.querySelector('.fnd-item[data-i="' + i + '"]');
    if (el) el.scrollIntoView({ block: "nearest" });
  }
  function focusRow(i) {
    if (i < 0 || i >= items.length) return;
    sel = i; mark(i);
    var el = list.querySelector('.fnd-item[data-i="' + i + '"]');
    if (el) el.focus({ preventScroll: true });
  }
  // preview fetch: a failed or broken answer becomes a visible error, never silence (polish item 5)
  function viewFetch(k) {
    return api("api/view?k=" + encodeURIComponent(k)).then(function (v) {
      return v && typeof v === "object" ? v : { ok: false, error: "the preview came back empty" };
    }, function () { return { ok: false, error: "FIND did not answer" }; });
  }
  function pick(i, store) {
    if (i < 0 || i >= items.length) return;
    sel = i; mark(i);
    var k = keyOf(items[i]);
    if (!k) return;
    if (store !== false) histCaptureScroll();
    openKey = k;
    if (store !== false) save(params());
    viewFetch(k).then(function (v) {
      paintView(v);
      if (v.ok && store !== false) histCommit();
    });
  }

  // ---------- preview ----------
  function chips(prefix, arr, runPrefix) {
    return (arr || []).map(function (v) {
      return '<button type="button" class="fnd-tag" data-run="' + esc((runPrefix || prefix) + v) + '">' + esc(prefix + v) + "</button>";
    }).join(" ");
  }
  var lastView = null;
  function pathLabel(v) { return (v.src_title ? v.src_title + " / " : "") + (v.path || ""); }
  var PV_IC = {
    close: '<svg class="rw-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true" focusable="false"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/></svg>',
    copy: '<svg class="rw-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5v-2a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/></svg>',
    code: '<svg class="rw-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m8.5 7.5-4.5 4.5 4.5 4.5M15.5 7.5 20 12l-4.5 4.5M13.2 5.5l-2.4 13"/></svg>',
    eye: '<svg class="rw-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M2.8 12S6.2 5.8 12 5.8 21.2 12 21.2 12 17.8 18.2 12 18.2 2.8 12 2.8 12Z"/><circle cx="12" cy="12" r="2.8"/></svg>'
  };
  function pvClose() {
    return '<button type="button" class="fnd-pv-btn" id="viewClose" data-tip="Close preview" data-key="Esc" aria-label="Close preview">' + PV_IC.close + "</button>";
  }
  function paintView(v) {
    view.hidden = false;
    lastView = v;
    if (!v.ok) {
      view.innerHTML = '<div class="fnd-view-bar fnd-pv-head"><div class="fnd-pv-left"><p class="fnd-pv-crumb">Preview</p></div><div class="fnd-pv-acts">' + pvClose() + "</div></div>" +
        '<p class="fnd-err" role="alert">The preview did not load: ' + esc(v.error || "unknown error") + "</p>";
      say("Preview did not load", true);
      return;
    }
    devopsPort = v.devops_port || devopsPort;
    var f = v.facts || {}, rows = [];
    var add = function (k, html) { if (html) rows.push("<tr><td>" + esc(k) + "</td><td>" + html + "</td></tr>"); };
    add("source", esc(f.src || ""));
    add("kind", esc((f.kind || "") + (f.ext ? " · " + f.ext : "")));
    add("modified", esc(when(f.mtime)));
    add("created", esc(f.created ? when(f.created) : ""));
    add("author", chips("", f.author, "author:"));
    add("type", chips("", f.type, "type:"));
    add("crate", v.crate ? chips("", [String(v.crate).replace(/^crate\./, "")], "crate:") : "");
    add("tags", chips("#", f.tags));
    add("CU pins", chips("#", f.pins));
    add("cites", chips("^", f.cites));
    add("$words", chips("$", f.words));
    add("crates cited", chips("", (f.crate_refs || []).map(function (c) { return String(c).replace(/^crate\./, ""); }), "crate:"));
    var fields = f.fields || {};
    // FND-F: front-matter fields already shown above (title, tags, author, created, type, crate) are not listed twice
    var shown = ["title", "tags", "author", "created", "type", "crate"];
    Object.keys(fields).filter(function (k) { return shown.indexOf(String(k).toLowerCase()) < 0; }).slice(0, 30).forEach(function (k) {
      add(k, esc([].concat(fields[k]).join(", ")));
    });
    add("in", '<span class="fnd-addr">' + esc(pathLabel(v)).replace(/\//g, '/<wbr>') + "</span>"); // source + path inside it, never the disk path
    var dv = f.devops && v.href ? '<a class="fnd-pv-dv" href="' + esc(devopsUrl(v.href)) + '" target="_blank" rel="noopener">Open in DEVOPS ↗</a>' : "";
    var notes = (v.notes || []).map(function (n) { return "<li><b>" + esc(n.title) + "</b> · " + esc(n.body) + "</li>"; }).join("");
    var threads = (v.threads || []).map(function (t) {
      return "<h3>" + esc(t.label) + " · " + (t.n || 0) + ' <button type="button" class="fnd-tag" data-run="' + esc(t.token || t.label) + '">Find</button></h3><ul class="fnd-thread">' +
        (t.hits || []).map(function (h) {
          return '<li><button type="button" class="fnd-link" data-k="' + esc(String(h.view || "").replace(/^.*k=/, "")) + '">' + esc(h.title) + '</button> <span class="fnd-addr">' + esc(h.address) + "</span></li>";
        }).join("") + "</ul>";
    }).join("");
    var isRose = (f.kind === "rosedoc") || /\.rosedoc(\/|$)/i.test(String(v.path || ""));
    var roseOpen = isRose ? '<button type="button" class="fnd-pv-btn fnd-pv-rose" id="openRose" data-tip="Open in roseDOC" aria-label="Open in roseDOC">' + ROSE_IC + "</button>" : "";
    var raw = viewMode() === "raw";
    var crumbBits = [];
    if (v.src_title) crumbBits.push(esc(v.src_title));
    if (v.path) crumbBits.push(esc(String(v.path).replace(/(\.rosedoc)\/file\.(md|sky)$/i, "$1")));
    var crumb = crumbBits.join(' / ') || esc(v.address || "");
    var fname = String(v.path || "").replace(/\/$/, "").split("/").pop() || "";
    var pk = /([^/]+)\.rosedoc(?:\/|$)/i.exec(String(v.path || ""));
    if (pk) fname = pk[1] + ".rosedoc";
    view.innerHTML = '<div class="fnd-view-bar fnd-pv-head"><div class="fnd-pv-left">' +
      '<p class="fnd-pv-crumb">' + crumb + (isRose ? ' <span class="fnd-kind is-rose fnd-pv-badge">' + ROSE_IC + "roseDOC</span>" : "") + "</p>" +
      "<h2>" + esc(v.title) + "</h2>" +
      (fname && fname !== v.title ? '<p class="fnd-pv-sub">' + esc(fname) + (v.where ? " · " + esc(v.where) : "") + "</p>" : (v.where ? '<p class="fnd-pv-sub">' + esc(v.where) + "</p>" : "")) +
      "</div>" +
      '<div class="fnd-pv-acts">' + roseOpen +
      '<button type="button" class="fnd-pv-btn fnd-copymd" id="copyMd" data-tip="Copy markdown" aria-label="Copy markdown">' + PV_IC.copy + "</button>" +
      '<button type="button" class="fnd-pv-btn fnd-pv-mode" id="modeToggle" data-tip="' + (raw ? "Show rendered" : "Show raw") + '" aria-label="' + (raw ? "Show rendered" : "Show raw") + '" aria-pressed="' + (raw ? "true" : "false") + '">' + (raw ? PV_IC.eye : PV_IC.code) + "</button>" +
      '<span class="fnd-seg fnd-seg-quiet" role="group" aria-label="preview" hidden>' +
      '<button type="button" data-mode="rendered">Rendered</button><button type="button" data-mode="raw">Raw</button></span>' +
      pvClose() + "</div></div>" +
      '<div id="viewText" class="fnd-text"></div>' +
      '<details class="fnd-pv-details"><summary class="fnd-acc-sum"><svg class="rw-ic fnd-acc-chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="m9 6 6 6-6 6"/></svg><span>Details' + (threads ? " &amp; cross-threads" : "") + "</span></summary>" +
      "<h3>Facts</h3><table>" + rows.join("") + "</table>" + dv +
      (notes ? "<h3>Cab notes</h3><ul>" + notes + "</ul>" : "") +
      (threads ? '<h3>Cross-threads</h3><div>' + threads + "</div>" : "") +
      "</details>";
    curText = v.text || "";
    paintText(f.ext || "", v.path || "");
    if (nv && nv.isRestoring()) {
      var cur = nv.current();
      if (cur && cur.scroll) view.scrollTop = cur.scroll;
    }
  }

  // ---------- preview text: Rendered (light markdown, copy keeps markdown) or Raw ----------
  var MODE_KEY = "fnd.preview.mode";
  function viewMode() { try { return localStorage.getItem(MODE_KEY) === "raw" ? "raw" : "rendered"; } catch (e) { return "rendered"; } }
  function paintText(ext, path) {
    var box = $("#viewText");
    if (!box) return;
    var mode = viewMode(), text = curText;
    ext = String(ext || "").toLowerCase();
    if (/(^|[\\/])file\.(md|sky)$/i.test(path)) ext = path.toLowerCase().endsWith(".sky") ? ".sky" : ".md";
    var md = ext === ".md" || ext === ".sky" || ext === ".markdown" || (ext === ".txt" && window.FINDMD && FINDMD.looksMarkdown(text)) ||
      ((ext === ".chip" || ext === ".txt") && /^---\s*$/.test(text.split("\n")[0] || ""));
    document.querySelectorAll(".fnd-seg [data-mode]").forEach(function (b) {
      var on = b.getAttribute("data-mode") === mode;
      b.classList.toggle("is-on", on); b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    var mt = $("#modeToggle");
    if (mt) {
      var toRaw = mode !== "raw";
      mt.innerHTML = toRaw ? PV_IC.code : PV_IC.eye;
      mt.setAttribute("data-tip", toRaw ? "Show raw" : "Show rendered");
      mt.setAttribute("aria-label", toRaw ? "Show raw" : "Show rendered");
      mt.setAttribute("aria-pressed", mode === "raw" ? "true" : "false");
      mt.classList.toggle("is-on", mode === "raw");
    }
    var fresh = box.cloneNode(false); // drop the old copy listener with the old blocks
    box.parentNode.replaceChild(fresh, box);
    box = fresh;
    if (mode === "rendered" && md && window.FINDMD) {
      var r = FINDMD.render(text, { sky: ext === ".sky", asset: function (src) {
        return "api/asset?k=" + encodeURIComponent(openKey) + "&p=" + encodeURIComponent(src);
      } });
      box.className = "fnd-text is-rendered";
      box.innerHTML = r.html;
      FINDMD.wireCopy(box, r.blocks);
      box.querySelectorAll("img").forEach(function (im) {
        im.addEventListener("error", function () { // outside the sources that are on, locked, or gone
          var sp = document.createElement("span");
          sp.className = "fnd-md-img"; sp.title = "image not available here";
          sp.setAttribute("data-md", im.getAttribute("data-md") || "");
          sp.textContent = "\uD83D\uDDBC " + (im.getAttribute("alt") || "image") + " (not available)";
          if (im.parentNode) im.parentNode.replaceChild(sp, im);
        });
      });
    } else {
      box.className = "fnd-text is-raw";
      box.innerHTML = "<pre>" + esc(text) + "</pre>";
    }
    markTerms(box, lastTerms);
  }
  function markTerms(box, terms) {
    var ts = (terms || []).map(function (t) { return String(t).toLowerCase(); }).filter(function (t) { return t.length > 1; });
    if (!ts.length) return;
    var walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), nodes = [], n;
    while ((n = walker.nextNode())) if (n.data.trim() && !(n.parentNode.closest && n.parentNode.closest("summary"))) nodes.push(n);
    var marks = 0;
    nodes.forEach(function (t) {
      var low = t.data.toLowerCase(), hits = [], k, at;
      ts.forEach(function (term) { for (at = low.indexOf(term); at >= 0; at = low.indexOf(term, at + term.length)) hits.push([at, at + term.length]); });
      if (!hits.length || marks > 2000) return;
      hits.sort(function (a, b) { return a[0] - b[0] || b[1] - a[1]; });
      var frag = document.createDocumentFragment(), pos = 0;
      for (k = 0; k < hits.length; k++) {
        if (hits[k][0] < pos) continue;
        if (hits[k][0] > pos) frag.appendChild(document.createTextNode(t.data.slice(pos, hits[k][0])));
        var m = document.createElement("mark");
        m.textContent = t.data.slice(hits[k][0], hits[k][1]);
        frag.appendChild(m); pos = hits[k][1]; marks++;
      }
      if (pos < t.data.length) frag.appendChild(document.createTextNode(t.data.slice(pos)));
      t.parentNode.replaceChild(frag, t);
    });
  }
  function copyText(text, btn) {
    copyRaw(text, function () { var was = btn.textContent; btn.textContent = "Copied"; setTimeout(function () { btn.textContent = was; }, 1200); });
  }
  function copyRaw(text, done) {
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(text).then(done, function () { fallback(); }); return; }
    fallback();
    function fallback() {
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); done(); } catch (e) { /* nothing */ }
      document.body.removeChild(ta);
    }
  }
  function closeView() {
    histCaptureScroll();
    view.hidden = true; openKey = ""; save(params());
    histCommit();
  }

  // ---------- wiring ----------
  var PHONE = window.matchMedia ? window.matchMedia("(max-width: 760px)") : { matches: false };
  function runQuery(text, fromView) {
    histCaptureScroll(); q.value = text; paintClear();
    if (fromView && PHONE.matches && !view.hidden) closeViewQuiet(); // FND-A: on the phone the preview covers the list, so show the new results
    histForce = true; run(true); q.focus();
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-run]");
    if (b) { e.preventDefault(); e.stopPropagation(); if ($("#help").contains(b)) $("#help").hidden = true; runQuery(b.getAttribute("data-run"), view.contains(b)); return; }
    var a = e.target.closest(".fnd-link[data-k]");
    if (a) {
      e.preventDefault();
      histCaptureScroll();
      openKey = a.getAttribute("data-k");
      save(params());
      viewFetch(openKey).then(function (v) { paintView(v); if (v.ok) histCommit(); });
      return;
    }
    if (e.target.id === "moreBtn") { pageLimit = Math.min(MAX, pageLimit + PAGE); moreAsk = true; run(true); return; }
    if (e.target.closest && e.target.closest("#viewClose")) { closeView(); return; }
    var mb = e.target.closest(".fnd-seg [data-mode]");
    if (mb) {
      try { localStorage.setItem(MODE_KEY, mb.getAttribute("data-mode")); } catch (err) { /* private mode */ }
      var vv = lastView || {};
      paintText((vv.facts || {}).ext || "", vv.path || "");
      return;
    }
    if (e.target.closest && e.target.closest("#copyMd")) { copyRaw(curText, function () { toast("Markdown copied.", "success"); }); return; }
    if (e.target.closest && e.target.closest("#modeToggle")) {
      var other = viewMode() === "raw" ? "rendered" : "raw";
      var seg = view.querySelector('.fnd-seg [data-mode="' + other + '"]');
      if (seg) seg.click();
      return;
    }
    var li = e.target.closest(".fnd-item");
    if (li) pick(+li.getAttribute("data-i"));
  });
  // The Filters accordion lives in the left search rail; searching never folds it away under her hands
  function foldAdv() { /* no-op since the three-pane layout */ }
  $("#bar").addEventListener("submit", function (e) { e.preventDefault(); foldAdv(); if (sel >= 0) pick(sel); else { histForce = true; run(true); } });
  q.addEventListener("input", function () { foldAdv(); paintClear(); run(false); });
  var qClear = $("#qClear");
  function paintClear() { if (qClear) qClear.hidden = !q.value; }
  if (qClear) qClear.addEventListener("click", function () {
    q.value = ""; paintClear();
    // × clears the whole search the way deleting the query by hand does: back to the calm welcome,
    // with the preview closed and no stray history chevron left over the empty state.
    if (!view.hidden) closeViewQuiet();
    histForce = true; run(true);
    if (!params().toString()) resetToWelcome();
    q.focus();
  });
  paintClear();
  q.addEventListener("keydown", function (e) {
    if (e.key === "ArrowDown") { e.preventDefault(); sel = Math.min(items.length - 1, sel + 1); mark(sel); }
    else if (e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(-1, sel - 1); mark(sel); }
    else if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && sel >= 0 && items[sel].devops) {
      e.preventDefault(); window.open(devopsUrl(items[sel].href), "_blank", "noopener");
    }
    // FND-B: with a preview open, Esc closes only the preview; the browser must not also clear the search box
    else if (e.key === "Escape" && !view.hidden) e.preventDefault();
  });
  // keyboard on the results (FND-B): Tab reaches rows; up/down move between them; Enter or Space opens one
  list.addEventListener("keydown", function (e) {
    var li = e.target.closest && e.target.closest(".fnd-item");
    if (!li) return;
    var i = +li.getAttribute("data-i");
    if (e.key === "ArrowDown") { e.preventDefault(); focusRow(Math.min(items.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); if (i > 0) focusRow(i - 1); else { sel = -1; mark(-1); q.focus(); } }
    else if ((e.key === "Enter" || e.key === " ") && e.target === li) {
      e.preventDefault();
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && items[i].devops) window.open(devopsUrl(items[i].href), "_blank", "noopener");
      else pick(i);
    }
  });
  list.addEventListener("focusin", function (e) {
    var li = e.target.closest && e.target.closest(".fnd-item");
    if (li && e.target === li) { sel = +li.getAttribute("data-i"); mark(sel); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !view.hidden) {
      e.preventDefault();
      var inView = view.contains(document.activeElement);
      closeView();
      if (inView) { if (sel >= 0) focusRow(sel); else q.focus(); }
    }
    else if (e.key === "/" && document.activeElement !== q && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); q.focus(); q.select(); }
  });
  var filtersAcc = $("#accFilters");
  function advOpen() { return !!(filtersAcc && filtersAcc.open); }
  function showAdv(on) {
    if (filtersAcc) filtersAcc.open = !!on;
    $("#advBtn").setAttribute("aria-expanded", on ? "true" : "false");
    paintChips();
  }
  if (filtersAcc) filtersAcc.addEventListener("toggle", function () {
    $("#advBtn").setAttribute("aria-expanded", filtersAcc.open ? "true" : "false");
    paintChips();
  });
  $("#advReset").addEventListener("click", function () {
    TEXT.concat(SELECT).forEach(function (k) { var el = $("#a_" + k); if (el) el.value = ""; });
    $("#a_plain").checked = false; tri = { is: {}, "in": {} }; paintTri(); clearRows();
    q.value = ""; paintClear(); typed = { q: "", ops: [] }; // FND-F: Reset is the whole search, box included
    closeViewQuiet(); histForce = true; run(true);
  });
  $("#advCopy").addEventListener("click", function () {
    var u = location.href;
    copyRaw(u, function () { toast("Search link copied.", "success"); });
  });
  $("#adv").addEventListener("input", function (e) {
    if (e.target.matches("input:not([type=checkbox]):not([type=date])")) { paintAsQuery(); run(false); }
  });
  $("#adv").addEventListener("change", function (e) {
    if (e.target.matches("select, input[type=checkbox], input[type=date], input[type=number]")) { paintAsQuery(); run(false); }
  });
  $("#helpBtn").addEventListener("click", function () {
    var h = $("#help");
    if (!h.hidden) { h.hidden = true; return; }
    h.hidden = false; // FND-G: the help card is in the page; its examples are data-run buttons
  });
  if ($("#helpClose")) $("#helpClose").addEventListener("click", function () { $("#help").hidden = true; $("#helpBtn").focus(); });
  function typingIn(el) {
    if (!el || !el.tagName) return false;
    if (el.isContentEditable) return true;
    if (el.tagName === "TEXTAREA" || el.tagName === "SELECT") return true;
    return el.tagName === "INPUT" && !/^(button|checkbox|radio|submit|reset|range|color|file)$/i.test(el.type || "");
  }
  document.addEventListener("keydown", function (e) {
    var h = $("#help");
    if (!h) return;
    if (e.key === "Escape" && !h.hidden && ctx.hidden) { // FND-G: Esc closes the help card
      e.preventDefault();
      var inHelp = h.contains(document.activeElement);
      h.hidden = true;
      if (inHelp) $("#helpBtn").focus();
      return;
    }
    if (e.key === "?" && !e.ctrlKey && !e.metaKey && !e.altKey && !typingIn(e.target) && !typingIn(document.activeElement)) {
      e.preventDefault(); // FND-G: ? opens the help card unless she is typing in a text field
      $("#helpBtn").click();
    }
  });

  // ---------- type-ahead (one dropdown, any input with data-ta / a field row) ----------
  var ta = $("#ta"), taFor = null, taItems = [], taOn = -1, taSeq = 0, taTimer = 0;
  function taFacet(el) {
    if (el.classList.contains("f-name")) return "field";
    if (el.classList.contains("f-v")) return "field:" + (el.closest(".fnd-frow").querySelector(".f-name").value.trim());
    return el.getAttribute("data-ta");
  }
  function taMulti(el) { return el.getAttribute("data-multi") === "1"; }
  function taToken(el) {
    if (!taMulti(el)) return el.value.trim();
    var parts = splitList(el.value.replace(/,\s*$/, ",\u0000"), true);
    var last = parts.length ? parts[parts.length - 1] : "";
    return last === "\u0000" ? "" : unquote(last).replace("\u0000", "").trim();
  }
  function taClose() { ta.hidden = true; taFor = null; taItems = []; taOn = -1; }
  function taPaint() {
    ta.innerHTML = taItems.map(function (it, i) {
      var extra = it.type && it.type !== "text" ? " · " + it.type : "";
      return '<div role="option" data-i="' + i + '" class="' + (i === taOn ? "is-on" : "") + '"><span>' + esc(it.value) +
        "</span><span>" + it.n + extra + "</span></div>";
    }).join("");
    var on = ta.querySelector(".is-on"); if (on) on.scrollIntoView({ block: "nearest" });
  }
  function taOpen(el) {
    var facet = taFacet(el);
    if (!facet || facet === "field:") { taClose(); return; }
    var my = ++taSeq;
    api("api/vocab/values?facet=" + encodeURIComponent(facet) + "&q=" + encodeURIComponent(taToken(el)) + "&limit=12").then(function (j) {
      if (my !== taSeq || document.activeElement !== el) return;
      taItems = j.items || [];
      var tok = taToken(el).toLowerCase();
      if (!taItems.length || (taItems.length === 1 && String(taItems[0].value).toLowerCase() === tok)) { taClose(); return; }
      taFor = el; taOn = -1;
      var r = el.getBoundingClientRect();
      ta.style.left = Math.round(r.left) + "px"; ta.style.top = Math.round(r.bottom + 2) + "px";
      ta.style.minWidth = Math.round(r.width) + "px";
      ta.hidden = false; taPaint();
    });
  }
  function taAccept(i) {
    var el = taFor, it = taItems[i];
    if (!el || !it) return;
    if (taMulti(el)) {
      var parts = splitList(el.value, true);
      if (taToken(el) && !/,\s*$/.test(el.value)) parts.pop();
      parts.push(/[,"]/.test(it.value) ? quote(it.value) : it.value);
      el.value = parts.join(", ") + ", ";
    } else {
      el.value = it.value;
    }
    taClose();
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new CustomEvent("ta-accept", { bubbles: true }));
  }
  function taWire(el) {
    el.setAttribute("autocomplete", "off");
    el.addEventListener("focus", function () { taOpen(el); });
    el.addEventListener("input", function () { clearTimeout(taTimer); taTimer = setTimeout(function () { taOpen(el); }, 110); });
    el.addEventListener("blur", function () { setTimeout(function () { if (taFor === el) taClose(); }, 150); });
    el.addEventListener("keydown", function (e) {
      if (ta.hidden || taFor !== el) { if (e.key === "ArrowDown") { e.preventDefault(); taOpen(el); } return; }
      if (e.key === "ArrowDown") { e.preventDefault(); taOn = Math.min(taItems.length - 1, taOn + 1); taPaint(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); taOn = Math.max(-1, taOn - 1); taPaint(); }
      else if (e.key === "Enter" && taOn >= 0) { e.preventDefault(); e.stopPropagation(); taAccept(taOn); }
      else if (e.key === "Tab" && !e.shiftKey) {
        taAccept(taOn >= 0 ? taOn : 0);
        if (taMulti(el)) e.preventDefault();
      }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); taClose(); }
    });
  }
  ta.addEventListener("mousedown", function (e) {
    var d = e.target.closest("[data-i]");
    if (d) { e.preventDefault(); taAccept(+d.getAttribute("data-i")); }
  });
  $("#adv").addEventListener("scroll", taClose, true);
  window.addEventListener("resize", taClose);
  document.querySelectorAll("#adv input[data-ta]").forEach(taWire);

  // ---------- field rows: any field the pages use; widgets follow the field's real values ----------
  var rows = [];
  function clearRows() { rows = []; $("#frows").innerHTML = ""; }
  function rowParam(r) {
    var name = r.name.value.trim();
    if (!name) return "";
    var v = "";
    if (r.init !== null) v = String(r.init).trim(); // widgets still loading: the value it came with
    else if (r.kind === "text") v = r.v.value.trim();
    else {
      var lo = r.lo.value.trim(), hi = r.hi.value.trim();
      v = lo && hi ? lo + ".." + hi : lo ? ">" + lo : hi ? "<" + hi : "";
    }
    return quote(name) + (v ? "=" + quote(v) : "");
  }
  function rangeParts(v) {
    v = String(v || "").trim();
    if (v.indexOf("..") >= 0) return v.split("..", 2);
    if (v[0] === ">") return [v.slice(1).replace(/^=/, ""), ""];
    if (v[0] === "<") return ["", v.slice(1).replace(/^=/, "")];
    return null;
  }
  function paintRowValue(r, kind, value, info) {
    r.kind = kind; r.init = null;
    var box = r.el.querySelector(".f-val");
    var badge = info && info.type && info.type !== "text"
      ? '<button type="button" class="fnd-ghost fnd-small f-swap" title="switch between a range and typed text">' + (kind === "text" ? "range" : "text") + "</button>" : "";
    if (kind === "text") {
      box.innerHTML = '<input class="f-v" placeholder="value (blank = has this field)" spellcheck="true">' + badge;
      r.v = box.querySelector(".f-v"); r.lo = r.hi = null;
      r.v.value = value || "";
      taWire(r.v);
    } else {
      var t = kind === "date" ? "date" : "number";
      var lims = info ? ' title="used: ' + esc(info.min) + " … " + esc(info.max) + '"' : "";
      box.innerHTML = '<span class="f-type">' + kind + '</span><input type="' + t + '" class="f-lo"' + lims + '> – <input type="' + t + '" class="f-hi"' + lims + ">" + badge;
      r.lo = box.querySelector(".f-lo"); r.hi = box.querySelector(".f-hi"); r.v = null;
      var rp = rangeParts(value) || ["", ""];
      r.lo.value = rp[0] || ""; r.hi.value = rp[1] || "";
    }
    var sw = box.querySelector(".f-swap");
    if (sw) sw.addEventListener("click", function () {
      paintRowValue(r, r.kind === "text" ? info.type : "text", "", info); paintAsQuery(); run(false);
    });
  }
  function typeRow(r, value) {
    var name = r.name.value.trim();
    if (!name) { paintRowValue(r, "text", value, null); return; }
    api("api/vocab/values?field=" + encodeURIComponent(name) + "&limit=1").then(function (j) {
      var info = j && j.type ? j : null;
      var wantRange = info && info.type !== "text" && (!value || rangeParts(value));
      paintRowValue(r, wantRange ? info.type : "text", value, info);
    }, function () { paintRowValue(r, "text", value, null); });
  }
  function addRow(name, value, mode) {
    var el = document.createElement("div");
    el.className = "fnd-frow";
    el.innerHTML = '<select class="f-mode" title="has / does not have"><option value="">has</option><option value="not">not</option></select>' +
      '<input class="f-name" placeholder="field name" spellcheck="true"><span class="f-val"></span>' +
      '<button type="button" class="f-del" title="remove">×</button>';
    $("#frows").appendChild(el);
    var r = { el: el, name: el.querySelector(".f-name"), kind: "text", v: null, lo: null, hi: null, mode: mode || "",
      init: value || "" };
    el.querySelector(".f-mode").value = r.mode;
    el.querySelector(".f-mode").addEventListener("change", function (e) { r.mode = e.target.value; });
    r.name.value = name || "";
    taWire(r.name);
    var last = r.name.value;
    var retype = function () { if (r.name.value.trim() !== last) { last = r.name.value.trim(); typeRow(r, ""); } };
    r.name.addEventListener("ta-accept", retype);
    r.name.addEventListener("change", retype);
    el.querySelector(".f-del").addEventListener("click", function () {
      rows = rows.filter(function (x) { return x !== r; }); el.remove(); paintAsQuery(); run(true);
    });
    rows.push(r);
    typeRow(r, value || "");
    return r;
  }
  $("#addField").addEventListener("click", function () { addRow("", "", "").name.focus(); });

  // ---------- the panel as typed query syntax (query.py reads it back the same) ----------
  function asQuery() {
    var out = [];
    var multi = function (id, key, neg) { splitList($("#a_" + id).value).forEach(function (v) { out.push(term(key, v, neg)); }); };
    multi("tag", "tag", false); multi("xtag", "tag", true); multi("cite", "cite", false); multi("word", "word", false);
    multi("crate", "crate", false); multi("author", "author", false); multi("ext", "ext", false);
    splitList($("#a_exclude").value).forEach(function (v) { out.push("-" + (/[\s"]/.test(v) ? quote(v) : v)); });
    rows.forEach(function (r) { var f = rowParam(r); if (f) { var lv = splitEq(f); out.push(term("field", lv[1], r.mode === "not", lv[0])); } });
    var mf = $("#a_mod_from").value, mt = $("#a_mod_to").value, cf = $("#a_made_from").value, ct = $("#a_made_to").value;
    if (mf || mt) out.push("modified:" + (mf && mt ? mf + ".." + mt : mf ? ">" + mf : "<" + mt));
    if (cf || ct) out.push("created:" + (cf && ct ? cf + ".." + ct : cf ? ">" + cf : "<" + ct));
    ["is", "in"].forEach(function (g) {
      Object.keys(tri[g]).forEach(function (v) { if (tri[g][v]) out.push((tri[g][v] < 0 ? "-" : "") + g + ":" + v); });
    });
    if ($("#a_match").value === "any") out.push("match:any");
    if ($("#a_sort").value) out.push("sort:" + $("#a_sort").value);
    return out.join(" ");
  }
  function paintAsQuery() { var el = $("#asQuery"); if (el) el.textContent = asQuery() || "(nothing set)"; }
  $("#asQueryUse").addEventListener("click", function () {
    var t = asQuery();
    if (!t) return;
    TEXT.concat(SELECT).forEach(function (k) { var el = $("#a_" + k); if (el) el.value = ""; });
    tri = { is: {}, "in": {} }; paintTri(); clearRows();
    q.value = (q.value.trim() + " " + t).trim();
    paintAsQuery(); run(true); q.focus();
  });

  // ---------- filter chips: every applied filter (panel + typed syntax) while the panel is closed ----------
  var typed = { q: "", ops: [] }; // operator tokens the server found in the search box (spans in UTF-16 units)
  function keepList(id, drop) {
    var el = $("#a_" + id), parts = splitList(el.value);
    parts.splice(drop, 1);
    el.value = parts.map(function (v) { return /[,"]/.test(v) ? quote(v) : v; }).join(", ");
  }
  function rowLabel(r) {
    var name = r.name.value.trim(), v = "";
    if (r.init !== null) v = String(r.init).trim();
    else if (r.kind === "text") v = r.v.value.trim();
    else {
      var lo = r.lo.value.trim(), hi = r.hi.value.trim();
      v = lo && hi ? lo + " – " + hi : lo ? "≥ " + lo : hi ? "≤ " + hi : "";
      return (r.mode === "not" ? "not " : "") + name + (v ? " " + v : "");
    }
    var rp = v ? rangeParts(v) : null;
    if (rp) v = rp[0] && rp[1] ? rp[0] + " – " + rp[1] : rp[0] ? "≥ " + rp[0] : "≤ " + rp[1];
    else if (v) v = "= " + v;
    return (r.mode === "not" ? "not " : "") + name + (v ? " " + v : "");
  }
  function chipList() {
    var out = [];
    var list = function (id, prefix, cls) {
      splitList($("#a_" + id).value).forEach(function (v, i) {
        out.push({ t: prefix + v, cls: cls, rm: function () { keepList(id, i); } });
      });
    };
    list("tag", "#", ""); list("xtag", "not #", "is-not"); list("cite", "^", ""); list("word", "$", "");
    list("crate", "crate ", ""); list("author", "author: ", ""); list("ext", "file: ", ""); list("exclude", "not ", "is-not");
    rows.forEach(function (r) {
      if (!r.name.value.trim()) return;
      out.push({ t: rowLabel(r), cls: r.mode === "not" ? "is-not" : "", rm: function () {
        rows = rows.filter(function (x) { return x !== r; }); r.el.remove();
      } });
    });
    [["mod", "modified"], ["made", "created"]].forEach(function (d) {
      var a = $("#a_" + d[0] + "_from").value, b = $("#a_" + d[0] + "_to").value;
      if (a || b) out.push({ t: d[1] + " " + (a && b ? a + " – " + b : a ? "≥ " + a : "≤ " + b), cls: "",
        rm: function () { $("#a_" + d[0] + "_from").value = ""; $("#a_" + d[0] + "_to").value = ""; } });
    });
    ["is", "in"].forEach(function (g) {
      Object.keys(tri[g]).forEach(function (v) {
        if (!tri[g][v]) return;
        out.push({ t: (tri[g][v] < 0 ? "not " : "") + g + ": " + v, cls: tri[g][v] < 0 ? "is-not" : "",
          rm: function () { delete tri[g][v]; paintTri(); } });
      });
    });
    if ($("#a_match").value === "any") out.push({ t: "match: any", cls: "", rm: function () { $("#a_match").value = ""; } });
    if ($("#a_sort").value) out.push({ t: "sort: " + $("#a_sort").selectedOptions[0].textContent, cls: "", rm: function () { $("#a_sort").value = ""; } });
    if ($("#a_plain").checked) out.push({ t: "plain DEVOPS", cls: "", rm: function () { $("#a_plain").checked = false; } });
    if (typed.q && typed.q === q.value.trim()) {
      typed.ops.forEach(function (o) { // typed in the box: × cuts that token out of the box
        out.push({ t: o.raw, cls: "is-typed" + (o.raw[0] === "-" ? " is-not" : ""), typed: o, rm: function () {
          var s = q.value.trim();
          q.value = (s.slice(0, o.u16[0]) + " " + s.slice(o.u16[1])).replace(/\s+/g, " ").trim();
        } });
      });
    }
    return out;
  }
  var chipItems = [];
  function paintChips() {
    var box = $("#chips");
    chipItems = chipList();
    box.hidden = !chipItems.length;
    box.innerHTML = chipItems.map(function (c, i) {
      return '<span class="fnd-fchip ' + c.cls + '"' + (c.typed ? ' title="typed in the search box"' : "") + '><span class="fc-t">' + esc(c.t) +
        '</span><button type="button" class="fc-x" data-chip="' + i + '" title="remove this filter" aria-label="remove ' + esc(c.t) + '">×</button></span>';
    }).join("") + (chipItems.length >= 2 ? '<button type="button" class="fnd-ghost fc-all" id="chipsAll">Clear all</button>' : "");
  }
  $("#chips").addEventListener("click", function (e) {
    var x = e.target.closest("[data-chip]");
    if (x) {
      var c = chipItems[+x.getAttribute("data-chip")];
      if (!c) return;
      c.rm();
      typed = { q: "", ops: [] };
      paintAsQuery(); run(true);
      return;
    }
    if (e.target.id === "chipsAll") {
      var s = q.value.trim();
      if (typed.q && typed.q === s) {
        typed.ops.slice().reverse().forEach(function (o) { s = s.slice(0, o.u16[0]) + " " + s.slice(o.u16[1]); });
        q.value = s.replace(/\s+/g, " ").trim();
      }
      TEXT.concat(SELECT).forEach(function (k) { var el = $("#a_" + k); if (el) el.value = ""; });
      $("#a_plain").checked = false; tri = { is: {}, "in": {} }; paintTri(); clearRows();
      typed = { q: "", ops: [] };
      paintAsQuery(); run(true);
    }
  });

  // ---------- right-click menu (FND-J, polish 2): results, preview, tag/crate chips, filter chips, type and source chips.
  // Text boxes keep the browser's own menu (cut / copy / paste). Long-press opens the same menu on touch screens.
  var ctx = $("#ctx"), ctxActs = [], ctxBack = null, ctxAt = 0, lpTimer = 0, lpAt = null, lpFired = false;
  function ctxClose(refocus) {
    if (ctx.hidden) return;
    ctx.hidden = true; ctx.innerHTML = ""; ctxActs = [];
    if (refocus && ctxBack && ctxBack.isConnected && ctxBack.focus) { try { ctxBack.focus({ preventScroll: true }); } catch (err) { /* gone */ } }
    ctxBack = null;
  }
  function ctxShow(x, y, acts, back) {
    ctxActs = acts; ctxBack = back || null;
    ctx.innerHTML = acts.map(function (a, i) {
      if (a === "-") return '<div class="fnd-ctx-sep" role="separator"></div>';
      return '<button type="button" role="menuitem" data-ctx="' + i + '">' + iconSvg(a.ic || iconFor(a.t)) +
        '<span class="rw-menu-label">' + esc(a.t) + "</span>" + (a.k ? '<span class="rw-menu-key" data-key="' + esc(a.k) + '" aria-hidden="true"></span>' : "") + "</button>";
    }).join("");
    ctx.hidden = false; ctxAt = Date.now();
    ctx.style.left = "0px"; ctx.style.top = "0px";
    var r = ctx.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight, pad = 6;
    ctx.style.left = Math.round(Math.max(pad, Math.min(x, vw - r.width - pad))) + "px"; // never off the right or bottom edge
    ctx.style.top = Math.round(Math.max(pad, Math.min(y, vh - r.height - pad))) + "px";
    var first = ctx.querySelector("button");
    if (first) first.focus({ preventScroll: true });
  }
  function noted(what) { return function () { say(what + " copied."); }; }
  function linkFor(k) {
    var p = params();
    if (k) p.set("k", k); else p.delete("k");
    var s = p.toString();
    return location.origin + location.pathname + (s ? "?" + s : "");
  }
  function triSet(g, v, to) { if (to) tri[g][v] = to; else delete tri[g][v]; paintTri(); run(true); }
  function ctxFor(t) {
    var acts = [], el;
    if ((el = t.closest(".fnd-fchip"))) {
      var x = el.querySelector("[data-chip]");
      if (x) acts.push({ t: "Remove filter", f: function () { x.click(); } });
      var all = $("#chipsAll");
      if (all) acts.push({ t: "Clear all", f: function () { all.click(); } });
      return acts;
    }
    if ((el = t.closest("[data-run]"))) {
      var tok = el.getAttribute("data-run");
      var fromView = view.contains(el);
      acts.push({ t: "Find " + tok, f: function () { runQuery(tok, fromView); } });
      acts.push({ t: "Add to search", f: function () { runQuery((q.value.trim() + " " + tok).trim(), fromView); } });
      if (!/\s/.test(tok)) acts.push({ t: "Leave out " + tok, f: function () { runQuery((q.value.trim() + " -" + tok).trim(), fromView); } });
      acts.push("-");
      acts.push({ t: "Copy " + tok, f: function () { copyRaw(tok, noted(tok)); } });
      return acts;
    }
    if ((el = t.closest(".fnd-checks [data-v]"))) {
      var g = el.getAttribute("data-g"), v = el.getAttribute("data-v"), now = tri[g][v] || 0;
      var name = el.classList.contains("fnd-src") ? (el.querySelector(".fnd-src-t") || el).textContent : v;
      if (now !== 1) acts.push({ t: "Only " + name, f: function () { triSet(g, v, 1); } });
      if (now !== -1) acts.push({ t: "Leave out " + name, f: function () { triSet(g, v, -1); } });
      if (now) acts.push({ t: "Clear this filter", f: function () { triSet(g, v, 0); } });
      var sw = el.querySelector(".fnd-sw");
      if (sw && !sw.disabled) {
        var on = sw.getAttribute("aria-checked") === "true";
        if (sourcesLocked) return acts;
        acts.push("-");
        acts.push({ t: on ? "Turn off (stop searching " + name + ")" : "Turn on (index and search " + name + ")", f: function () { sw.click(); } });
      }
      return acts;
    }
    if ((el = t.closest(".fnd-item"))) {
      var i = +el.getAttribute("data-i"), it = items[i];
      if (!it) return acts;
      var k = keyOf(it);
      acts.push({ t: "Open preview", k: "Enter", f: function () { pick(i); } });
      if (it.kind === "rosedoc") acts.push({ t: "Open in roseDOC", f: function () { openInRoseDoc(keyOf(it), it.title); } });
      var surf = surfaceFor(it); // FND-J: only when the owning ROM can open it from its crate id
      if (surf) acts.push({ t: "Open on Surface", f: function () { openOnSurface(surf.rom, surf.crate); } });
      if (it.devops && it.href) acts.push({ t: "Open in DEVOPS ↗", f: function () { window.open(devopsUrl(it.href), "_blank", "noopener"); } });
      acts.push("-");
      if (k) acts.push({ t: "Copy link", f: function () { copyRaw(linkFor(k), noted("Link")); } });
      var like = moreLikeThis(it);
      if (like) acts.push({ t: "Find more like this", f: function () { runQuery(like, false); } });
      acts.push({ t: "Copy address", f: function () { copyRaw(it.address || "", noted("Address")); } });
      acts.push({ t: "Copy title", f: function () { copyRaw(it.title || "", noted("Title")); } });
      return acts;
    }
    if (!view.hidden && view.contains(t)) {
      var th = t.closest(".fnd-link[data-k]");
      if (th) { acts.push({ t: "Open preview", f: function () { th.click(); } }); acts.push("-"); }
      var a = t.closest("a[href]");
      if (a) {
        var href = a.href;
        acts.push({ t: "Open link ↗", f: function () { window.open(href, "_blank", "noopener"); } });
        acts.push({ t: "Copy link address", f: function () { copyRaw(href, noted("Link address")); } });
        acts.push("-");
      }
      var picked = String(window.getSelection ? window.getSelection() : "").trim();
      if (picked) {
        acts.push({ t: "Copy", f: function () { copyRaw(picked, noted("Selection")); } });
        acts.push({ t: "Find selection", f: function () { runQuery(/\s/.test(picked) ? '"' + picked.replace(/"/g, "") + '"' : picked, true); } });
        acts.push("-");
      }
      var vv = lastView || {}, dv = view.querySelector(".fnd-view-bar a[href]");
      if (vv.ok && $("#openRose")) acts.push({ t: "Open in roseDOC", f: function () { openInRoseDoc(openKey, vv.title); } });
      if (dv) acts.push({ t: "Open in DEVOPS ↗", f: function () { window.open(dv.href, "_blank", "noopener"); } });
      if (vv.ok) {
        var k2 = openKey;
        if (k2) acts.push({ t: "Copy link", f: function () { copyRaw(linkFor(k2), noted("Link")); } });
        acts.push({ t: "Copy markdown", f: function () { copyRaw(curText, noted("Markdown")); } });
        acts.push({ t: "Copy path", f: function () { copyRaw(pathLabel(vv), noted("Path")); } });
        var other = viewMode() === "raw" ? "rendered" : "raw";
        var seg = view.querySelector('.fnd-seg [data-mode="' + other + '"]');
        if (seg) acts.push({ t: other === "raw" ? "Show raw" : "Show rendered", f: function () { seg.click(); } });
      }
      acts.push({ t: "Close preview", f: function () { closeView(); if (sel >= 0) focusRow(sel); else q.focus(); } });
      while (acts.length && acts[acts.length - 1] === "-") acts.pop();
      return acts;
    }
    return acts;
  }
  // FND-J: Find more like this = the result's tags, plus the words of its title, any of them matching
  // filler words: file-ish nouns and common English stop words, not useful for "more like this"
  var FILLER = {};
  ("card crate chip note notes page file untitled copy draft new the and but for nor yet with from into onto over under about " +
   "after before between through during without within along across around because while where when what which who whom whose " +
   "why how all any both each few more most other some such only own same than too very can will just should now not are was " +
   "were been being have has had does did doing would could may might must shall its it's his her hers their theirs our ours " +
   "your yours this that these those there here then them they she him you one two out off per via also get got let say said").split(" ").forEach(function (w) { FILLER[w] = 1; });
  function moreLikeThis(it) {
    var parts = [], seen = {};
    var tagWords = {};
    (it.tags || []).slice(0, 6).forEach(function (t) {
      t = String(t || "").trim();
      if (!t || seen["#" + t.toLowerCase()]) return;
      seen["#" + t.toLowerCase()] = 1;
      t.toLowerCase().split(/[^\p{L}\p{N}_'-]+/u).forEach(function (w) { if (w) tagWords[w] = 1; });
      parts.push((/\s/.test(t) ? '"' + t.replace(/"/g, "") + '"' : t));
    });
    String(it.title || "").split(/[^\p{L}\p{N}_'-]+/u).forEach(function (w) {
      w = w.replace(/^[ '-]+|[ '-]+$/g, "");
      var lw = w.toLowerCase();
      if (w.length < 3 || seen[lw] || tagWords[lw] || FILLER[lw] || parts.length >= 10) return;
      seen[lw] = 1; parts.push(/[:#^$]/.test(w) ? '"' + w.replace(/"/g, "") + '"' : w);
    });
    if (!parts.length) return "";
    return parts.join(" ") + (parts.length > 1 ? " match:any" : "");
  }
  // FND-J: Open on Surface. DATBOX opens a card from its crate id (the desk's open-rom hand-off). Only sources whose
  // results DATBOX holds get it; MED and the others would need a disk path, which the page does not have.
  var SURFACE_CRATE_SRC = { datbox: "cc.dbx", blotters: "cc.dbx" };
  function surfaceFor(it) {
    var rom = SURFACE_CRATE_SRC[String(it.src || "").toLowerCase()];
    var m = /^(?:crate\.)?([0-9A-Fa-f]{16})$/.exec(String(it.crate || "").trim());
    return rom && m ? { rom: rom, crate: "crate." + m[1].toUpperCase() } : null;
  }
  function openOnSurface(rom, crate) {
    var host = window.pywebview && window.pywebview.api;
    if (host && typeof host.open_rom === "function") { host.open_rom(rom, crate); say("Opening in DATBOX on Surface"); return; }
    if (window.parent && window.parent !== window) {
      try { window.parent.postMessage({ desk: "cc.srf", t: "open-rom", rom: rom, path: crate }, "*"); say("Opening in DATBOX on Surface"); return; } catch (e) {}
    }
    say("Open on Surface works when FIND is open on Surface.", true);
  }
  function ctxSkip(t) { return !t || !t.closest || !!t.closest("input, textarea, select, [contenteditable], header[data-deck-chrome]"); }
  document.addEventListener("contextmenu", function (e) {
    var t = e.target;
    if (t && t.closest && t.closest("#ctx")) { e.preventDefault(); return; }
    if (ctxSkip(t)) { ctxClose(false); return; }
    var acts = ctxFor(t);
    if (!acts.length) { ctxClose(false); return; }
    e.preventDefault();
    var x = e.clientX, y = e.clientY;
    if (!x && !y) { var r = t.getBoundingClientRect(); x = r.left + 8; y = r.top + Math.min(r.height, 24); } // menu key / Shift+F10
    ctxShow(x, y, acts, t.closest("[tabindex], button, a") || t);
  });
  ctx.addEventListener("click", function (e) {
    var b = e.target.closest("[data-ctx]");
    if (!b) return;
    var a = ctxActs[+b.getAttribute("data-ctx")];
    ctxClose(true);
    if (a && a.f) a.f();
  });
  document.addEventListener("pointerdown", function (e) {
    if (!ctx.hidden && !ctx.contains(e.target)) ctxClose(false);
    if (e.pointerType !== "touch" || ctxSkip(e.target)) return;
    clearTimeout(lpTimer); lpFired = false; lpAt = [e.clientX, e.clientY];
    var t = e.target;
    lpTimer = setTimeout(function () {
      var acts = ctxFor(t);
      if (acts.length) { lpFired = true; ctxShow(lpAt[0], lpAt[1], acts, t.closest("[tabindex], button, a") || t); }
    }, 550);
  }, true);
  document.addEventListener("pointermove", function (e) {
    if (lpAt && (Math.abs(e.clientX - lpAt[0]) > 10 || Math.abs(e.clientY - lpAt[1]) > 10)) clearTimeout(lpTimer);
  }, true);
  ["pointerup", "pointercancel"].forEach(function (n) { document.addEventListener(n, function () { clearTimeout(lpTimer); }, true); });
  document.addEventListener("click", function (e) { // the finger lifting after a long-press is not a tap
    if (lpFired) { lpFired = false; if (!ctx.contains(e.target)) { e.preventDefault(); e.stopPropagation(); } }
  }, true);
  window.addEventListener("keydown", function (e) {
    if (ctx.hidden) return;
    var bs = [].slice.call(ctx.querySelectorAll("button")), i = bs.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); ctxClose(true); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault(); e.stopPropagation();
      bs[e.key === "ArrowDown" ? (i + 1) % bs.length : (i - 1 + bs.length) % bs.length].focus();
    }
    else if (e.key === "Home" || e.key === "End") { e.preventDefault(); e.stopPropagation(); bs[e.key === "Home" ? 0 : bs.length - 1].focus(); }
    else if (e.key === "Tab") ctxClose(false);
  }, true);
  window.addEventListener("resize", function () { ctxClose(false); });
  window.addEventListener("blur", function () { ctxClose(false); });
  document.addEventListener("scroll", function (e) { // a scroll still settling from before the menu opened does not count
    if (!ctx.contains(e.target) && Date.now() - ctxAt > 200) ctxClose(false);
  }, true);

  if ($("navback")) $("navback").onclick = function () { histGo(-1); };
  if ($("navfwd")) $("navfwd").onclick = function () { histGo(1); };
  if (nv) {
    histLoad(histMind);
    nv.setRestoring(true);
    nv.bindKeys(function () { histGo(-1); }, function () { histGo(1); }, function (target) {
      var n = target || document.activeElement;
      return !!(n && n.tagName && /^(INPUT|TEXTAREA|SELECT)$/.test(n.tagName) || (n && n.isContentEditable));
    });
    window.addEventListener("desk-mindset", function (e) {
      var id = mindsetId(e && e.detail && e.detail.id);
      if (!id || id === histMind) return;
      histCaptureScroll();
      histStore();
      histMind = id;
      histLoad(id);
    });
  }
  load(new URLSearchParams(location.search));
  paintClear();
  paintAsQuery();
  if (q.value || location.search) run(true);
  showAdv(false); // Filters start folded in the rail
  if (!(q.value || location.search)) {
    histBooting = false;
    if (nv) { nv.setRestoring(false); if (!nv.current()) histCommit(); else histPaint(); }
  }
  if (openKey) viewFetch(openKey).then(paintView);

  // ======================================================================
  // fileFIND · Rosewood OS luxury polish (RW_LUX 20261227)
  // ======================================================================
  var ROSE_IC = '<svg class="rw-ic fnd-rose-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 12C10.07 10.97 8.96 9.38 8.96 7.84C8.96 6.3 10.32 5.05 12 5.05C13.68 5.05 15.04 6.3 15.04 7.84C15.04 9.38 13.93 10.97 12 12Z"/><path d="M12 12C13.03 10.07 14.62 8.96 16.16 8.96C17.7 8.96 18.95 10.32 18.95 12C18.95 13.68 17.7 15.04 16.16 15.04C14.62 15.04 13.03 13.93 12 12Z"/><path d="M12 12C13.93 13.03 15.04 14.62 15.04 16.16C15.04 17.7 13.68 18.95 12 18.95C10.32 18.95 8.96 17.7 8.96 16.16C8.96 14.62 10.07 13.03 12 12Z"/><path d="M12 12C10.97 13.93 9.38 15.04 7.84 15.04C6.3 15.04 5.05 13.68 5.05 12C5.05 10.32 6.3 8.96 7.84 8.96C9.38 8.96 10.97 10.07 12 12Z"/></svg>';
  var KIND_LABEL = { page: "Page", rosedoc: "roseDOC", skydoc: "skyDOC", note: "Note", chip: "Chip", txt: "Text", code: "Code", bank: "Bank" };
  function kindLabel(k) { return KIND_LABEL[k] || k || ""; }

  var EXTRA_IC = {
    search: '<circle cx="10.75" cy="10.75" r="6.25"/><path d="m15.5 15.5 4.5 4.5"/>',
    eye: '<path d="M2.8 12S6.2 5.8 12 5.8 21.2 12 21.2 12 17.8 18.2 12 18.2 2.8 12 2.8 12Z"/><circle cx="12" cy="12" r="2.8"/>',
    doc: '<path d="M13.5 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9Z"/><path d="M13.5 3.5V9H19"/><path d="M8.5 13h7M8.5 16.5h4.5"/>',
    open: '<path d="M3.5 17.5V7a2 2 0 0 1 2-2h3.8l2 2.2h6.2a2 2 0 0 1 2 2v1.3"/><path d="M3.5 17.5 6 11.8a2 2 0 0 1 1.8-1.3h11.4a1.4 1.4 0 0 1 1.3 1.9l-2 5.3a2 2 0 0 1-1.9 1.3H5a1.5 1.5 0 0 1-1.5-1.5Z"/>',
    link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5v-2a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    clear: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    similar: '<circle cx="9" cy="12" r="5.5"/><circle cx="15" cy="12" r="5.5"/>',
    external: '<path d="M7 17 17 7"/><path d="M9 7h8v8"/>',
    power: '<path d="M12 4v8"/><path d="M7.2 6.8a7 7 0 1 0 9.6 0"/>',
    code: '<path d="m8.5 7.5-4.5 4.5 4.5 4.5M15.5 7.5 20 12l-4.5 4.5M13.2 5.5l-2.4 13"/>',
    keyboard: '<rect x="3" y="6" width="18" height="12" rx="2.5"/><path d="M7 10h.01M10.3 10h.01M13.7 10h.01M17 10h.01M8 14h8"/>',
    help: '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.6a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .8-1 1.6"/><path d="M12 16.8h.01"/>',
    sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    restart: '<path d="M4.5 12a7.5 7.5 0 1 0 2.3-5.4"/><path d="M4.5 4.5v4h4"/>',
    check: '<path d="m4.75 12.5 4.75 4.75L19.25 7"/>',
    palette: '<path d="M12 3.5a8.5 8.5 0 0 0 0 17c1.4 0 2-1 1.6-2.1-.5-1.4.4-2.6 1.9-2.6h1.6a3.4 3.4 0 0 0 3.4-3.4c0-5-3.8-8.9-8.5-8.9Z"/><circle cx="7.8" cy="11.5" r=".9"/><circle cx="10.5" cy="7.6" r=".9"/><circle cx="15.2" cy="8.2" r=".9"/>',
    chevron: '<path d="m9 6 6 6-6 6"/>'
  };
  function iconSvg(name) {
    if (window.RW && name && !EXTRA_IC[name]) {
      var el = RW.icon(name);
      if (el && el.innerHTML) return el.outerHTML;
    }
    var body = EXTRA_IC[name] || (window.RW ? "" : "");
    if (!body && window.RW) { var e2 = RW.icon(name || "doc"); return e2.outerHTML; }
    return '<svg class="rw-ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + body + "</svg>";
  }
  function iconFor(t) {
    t = String(t || "");
    if (/^Open in roseDOC/.test(t)) return "convert-to-rose";
    if (/^Open preview/.test(t)) return "eye";
    if (/^Open on Surface/.test(t)) return "pop";
    if (/^Open /.test(t)) return "external";
    if (/^Copy path/.test(t)) return "copy-path";
    if (/^Copy markdown/.test(t)) return "doc";
    if (/^Copy link/.test(t)) return "link";
    if (/^Copy/.test(t)) return "copy";
    if (/^Find more like/.test(t)) return "similar";
    if (/^Find selection/.test(t)) return "search";
    if (/^Find /.test(t)) return "search";
    if (/^Add to search/.test(t)) return "plus";
    if (/^Leave out/.test(t)) return "minus";
    if (/^Only /.test(t)) return "check";
    if (/^Clear/.test(t) || /^Remove/.test(t)) return "clear";
    if (/^Turn /.test(t)) return "power";
    if (/^Show (raw|rendered)/.test(t)) return "code";
    if (/^Close/.test(t)) return "clear";
    if (/Keyboard/.test(t)) return "keyboard";
    if (/syntax|help/i.test(t)) return "help";
    if (/Restart/.test(t)) return "restart";
    if (/Dress/.test(t)) return "palette";
    if (/Advanced/.test(t)) return "sliders";
    return "doc";
  }

  function toast(msg, kind) {
    if (window.RosewoodToast && typeof RosewoodToast.show === "function" && document.documentElement.hasAttribute("data-rosewood-hosted")) {
      RosewoodToast.show(msg, { kind: kind || "info" });
      return;
    }
    if (window.RW) RW.toast(msg, kind);
  }

  // ---------- modal (replaces window.prompt; also the shortcut list) ----------
  var modal = $("#rwModal"), modalDone = null;
  function rwModalOpen(opts) {
    $("#rwModalTitle").textContent = opts.title || "";
    $("#rwModalText").textContent = opts.message || "";
    $("#rwModalBody").innerHTML = opts.body || "";
    var field = $("#rwModalField");
    field.hidden = !opts.prompt;
    $("#rwModalInput").value = opts.value || "";
    $("#rwModalCancel").hidden = !!opts.alert;
    $("#rwModalOk").textContent = opts.ok || "OK";
    modalDone = opts.done || null;
    if (!modal.open) modal.showModal();
    setTimeout(function () { if (opts.prompt) { $("#rwModalInput").focus(); $("#rwModalInput").select(); } else $("#rwModalOk").focus(); }, 0);
  }
  function rwPrompt(title, message, value) { rwModalOpen({ title: title, message: message, prompt: true, value: value, ok: "Done", alert: true }); }
  $("#rwModalForm").addEventListener("submit", function () { if (modalDone) modalDone($("#rwModalInput").value); modalDone = null; });
  $("#rwModalCancel").addEventListener("click", function () { modal.close(); modalDone = null; });

  function showShortcuts() {
    var rows = [
      ["/", "Jump to the search box"], ["Ctrl K", "Jump to the search box"],
      ["Enter", "Preview the picked result"], ["↑ ↓", "Pick a result"],
      ["Ctrl Shift F", "Show or hide Advanced search"], ["Ctrl B", "Show or hide the sources rail"],
      ["Ctrl Enter", "Open a DEVOPS result in DEVOPS"], ["Alt ←  Alt →", "Back and forward"],
      ["Esc", "Close the menu, help, Advanced search, or preview"], ["?", "Search syntax help"], ["Ctrl /", "Keyboard shortcuts"]
    ];
    rwModalOpen({ title: "Keyboard shortcuts", alert: true, ok: "Done", body: '<dl class="rw-modal-keys">' + rows.map(function (r) {
      return "<dt><kbd>" + esc(r[0]) + "</kbd></dt><dd>" + esc(r[1]) + "</dd>";
    }).join("") + "</dl>" });
  }

  // ---------- roseDOC: open the document in roseDOC ----------
  function openInRoseDoc(k, title) {
    if (!k) return;
    api("api/rosedoc?k=" + encodeURIComponent(k)).then(function (j) {
      if (!j.ok || !j.folder) { toast("Couldn't open this roseDOC right now.", "error"); return; }
      var host = window.pywebview && window.pywebview.api;
      if (host && typeof host.open_rom === "function") { host.open_rom("cc.rdm", j.folder); toast("Opening in roseDOC", "info"); return; }
      if (window.parent && window.parent !== window) {
        try { window.parent.postMessage({ desk: "cc.srf", t: "open-rom", rom: "cc.rdm", path: j.folder }, "*"); toast("Opening in roseDOC", "info"); return; } catch (e) {}
      }
      copyRaw(j.folder, function () { toast("roseDOC opens from the Rosewood desk. The document's folder was copied.", "info"); });
    }, function () { toast("Couldn't open this roseDOC right now.", "error"); });
  }
  document.addEventListener("click", function (e) {
    if (e.target.closest && e.target.closest("#openRose")) { e.preventDefault(); openInRoseDoc(openKey, (lastView || {}).title); }
  });

  // ---------- rail ----------
  var bodyEl = $("#rwBody"), RAIL_KEY = "fnd.rail.shut";
  function railShut(on, store) {
    bodyEl.classList.toggle("is-rail-shut", !!on);
    bodyEl.classList.toggle("rail-peek", !on && PHONE.matches);
    $("#railShut").setAttribute("aria-expanded", on ? "false" : "true");
    $("#railOpen").hidden = !on;
    $("#railOpen").setAttribute("aria-expanded", on ? "false" : "true");
    if (store !== false) { try { localStorage.setItem(RAIL_KEY, on ? "1" : "0"); } catch (e) {} }
  }
  $("#railShut").addEventListener("click", function () { railShut(true); $("#railOpen").focus(); });
  $("#railOpen").addEventListener("click", function () { railShut(false); $("#railShut").focus(); });
  try { if (localStorage.getItem(RAIL_KEY) === "1") railShut(true, false); } catch (e) {}

  // ---------- result types in the rail (same tri-state as Advanced) ----------
  var railTypes = $("#railTypes");
  [["page", "Pages"], ["note", "Notes"], ["chip", "Chips"], ["txt", "Text"], ["skydoc", "skyDOC"], ["code", "Code"], ["bank", "Banks"]].forEach(function (t) {
    triChip(railTypes, "is", t[0], t[1]);
  });
  var roseOnly = $("#railRose");
  function paintRoseOnly() { roseOnly.setAttribute("aria-pressed", tri.is.rosedoc === 1 ? "true" : "false"); }
  roseOnly.addEventListener("click", function () {
    if (tri.is.rosedoc === 1) delete tri.is.rosedoc; else tri.is.rosedoc = 1;
    paintTri(); paintRoseOnly(); run(true);
  });
  var paintTriBase = paintTri;
  paintTri = function () { paintTriBase(); paintRoseOnly(); paintAdvCount(); };
  function paintAdvCount() {
    var n = chipList().filter(function (c) { return !c.typed; }).length;
    var b = $("#advCount");
    b.hidden = !n;
    b.textContent = n ? String(n) : "";
  }

  // ---------- welcome ----------
  function paintWelcome() {
    var searched = !!(q.value.trim() || params().toString().replace(/(^|&)k=[^&]*/, ""));
    $(".fnd-results").classList.toggle("has-search", searched);
  }
  // Nothing searched and nothing filtered: show the welcome, drop stale results, and park the history chevrons.
  function resetToWelcome() {
    seq++; // drop any search answer still on its way; the pending go() saves the emptied address bar
    list.innerHTML = ""; status.textContent = ""; items = []; typed = { q: "", ops: [] }; paintChips();
    if (!view.hidden) closeViewQuiet();
    paintWelcome();
    document.body.classList.toggle("fnd-is-welcome", !$(".fnd-results").classList.contains("has-search"));
  }
  var paintWelcomeBase = paintWelcome;
  paintWelcome = function () {
    paintWelcomeBase();
    document.body.classList.toggle("fnd-is-welcome", !$(".fnd-results").classList.contains("has-search"));
  };
  var drawBase = draw;
  draw = function () { drawBase(); paintWelcome(); };
  q.addEventListener("input", paintWelcome);

  // ---------- Advanced drawer close + help backdrop ----------
  $("#helpBack").addEventListener("mousedown", function (e) { if (e.target === $("#helpBack")) { $("#help").hidden = true; $("#helpBack").hidden = true; } });
  var helpObs = new MutationObserver(function () { $("#helpBack").hidden = $("#help").hidden; });
  helpObs.observe($("#help"), { attributes: true, attributeFilter: ["hidden"] });
  $("#helpBack").hidden = $("#help").hidden;

  // ---------- overflow menu (rare utilities) ----------
  var moreBtn = $("#moreMenu");
  function openMore() {
    var r = moreBtn.getBoundingClientRect();
    var acts = [];
    if (params().toString()) acts.push({ t: "Copy link to this search", ic: "link", f: function () {
      copyRaw(linkFor(openKey), function () { toast("Search link copied.", "success"); });
    } });
    acts.push({ t: "Search syntax", ic: "help", k: "?", f: function () { if ($("#help").hidden) $("#helpBtn").click(); } });
    acts.push({ t: "Keyboard shortcuts", ic: "keyboard", k: "Ctrl /", f: showShortcuts });
    ctxShow(r.right - 220, r.bottom + 6, acts, moreBtn);
    moreBtn.setAttribute("aria-expanded", "true");
  }
  moreBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    if (!ctx.hidden && moreBtn.getAttribute("aria-expanded") === "true") { ctxClose(false); return; }
    openMore();
  });
  var ctxCloseBase = ctxClose;
  ctxClose = function (refocus) { ctxCloseBase(refocus); moreBtn.setAttribute("aria-expanded", "false"); $("#cartBtn").setAttribute("aria-expanded", "false"); };

  // ---------- cartridge menu (standalone; the desk draws its own when hosted) ----------
  var cartBtn = $("#cartBtn");
  function skinList() {
    var out = [];
    try {
      var packs = window.__dsc && typeof __dsc.list === "function" ? __dsc.list() : null;
      if (packs && packs.length) packs.forEach(function (p) { out.push({ id: p.code || p.id, name: p.label || p.name || p.code }); });
    } catch (e) {}
    if (!out.length) out = [{ id: "cc.dex", name: "Orbital Obsidian" }, { id: "cc.dxl", name: "Solar Alabaster" }];
    return out;
  }
  function currentPick() { try { return localStorage.getItem("dsc-pick:cc.fnd") || ""; } catch (e) { return ""; } }
  cartBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    if (!ctx.hidden && cartBtn.getAttribute("aria-expanded") === "true") { ctxClose(false); return; }
    var r = cartBtn.getBoundingClientRect();
    var acts = [{ t: "Dress-up…", ic: "palette", f: function () { setTimeout(openDress, 0); } }];
    acts.push({ t: "Search syntax", ic: "help", f: function () { if ($("#help").hidden) $("#helpBtn").click(); } });
    acts.push({ t: "Restart ROM", ic: "restart", f: function () { location.reload(); } });
    ctxShow(r.left, r.bottom + 6, acts, cartBtn);
    cartBtn.setAttribute("aria-expanded", "true");
  });
  function openDress() {
    var r = cartBtn.getBoundingClientRect();
    var pick = currentPick();
    var acts = [{ t: (pick ? "" : "✓ ") + "Follow Rosewood OS", ic: "check", f: function () {
      try { localStorage.removeItem("dsc-pick:cc.fnd"); } catch (e) {}
      location.reload();
    } }];
    skinList().forEach(function (s) {
      acts.push({ t: (pick === s.id ? "✓ " : "") + s.name, ic: "palette", f: function () {
        try { localStorage.setItem("dsc-pick:cc.fnd", s.id); } catch (e) {}
        if (window.__dsc && typeof __dsc.pick === "function") { try { __dsc.pick(s.id); return; } catch (e) {} }
        location.reload();
      } });
    });
    ctxShow(r.left, r.bottom + 6, acts, cartBtn);
  }

  // ---------- shortcuts ----------
  document.addEventListener("keydown", function (e) {
    var mod = e.ctrlKey || e.metaKey;
    if (mod && e.shiftKey && (e.key === "F" || e.key === "f")) { e.preventDefault(); $("#advBtn").click(); return; }
    if (mod && !e.shiftKey && (e.key === "b" || e.key === "B")) { e.preventDefault(); (bodyEl.classList.contains("is-rail-shut") ? $("#railOpen") : $("#railShut")).click(); return; }
    if (mod && !e.shiftKey && (e.key === "k" || e.key === "K")) { e.preventDefault(); q.focus(); q.select(); return; }
    if (mod && e.key === "/") { e.preventDefault(); showShortcuts(); return; }
    if (e.key === "Escape" && advOpen() && ctx.hidden && $("#help").hidden && view.hidden && !modal.open && ta.hidden) {
      // Esc folds the Filters accordion once menus, help and the preview are closed
      if ($("#adv").contains(document.activeElement)) { e.preventDefault(); showAdv(false); $("#advBtn").focus(); }
    }
  });

  // status notes ("Link copied.") become top-center toasts
  var sayBase = say;
  say = function (msg, bad) {
    if (/copied\.$/.test(msg) || /^Opening in/.test(msg)) { toast(msg.replace(/\.$/, "") + ".", bad ? "error" : "success"); return; }
    sayBase(msg, bad);
  };

})();
