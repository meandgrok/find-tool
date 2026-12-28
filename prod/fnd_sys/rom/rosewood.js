/* roseDOC · Rosewood OS chrome helpers (RW_LUX 20261227)
   Shared SVG action icons, the skin-styled tooltip, and the standard toast. */
(function () {
  "use strict";
  var ICONS = {
  "convert-to-rose": "<path d=\"M12 12C10.07 10.97 8.96 9.38 8.96 7.84C8.96 6.3 10.32 5.05 12 5.05C13.68 5.05 15.04 6.3 15.04 7.84C15.04 9.38 13.93 10.97 12 12Z\"/><path d=\"M12 12C13.03 10.07 14.62 8.96 16.16 8.96C17.7 8.96 18.95 10.32 18.95 12C18.95 13.68 17.7 15.04 16.16 15.04C14.62 15.04 13.03 13.93 12 12Z\"/><path d=\"M12 12C13.93 13.03 15.04 14.62 15.04 16.16C15.04 17.7 13.68 18.95 12 18.95C10.32 18.95 8.96 17.7 8.96 16.16C8.96 14.62 10.07 13.03 12 12Z\"/><path d=\"M12 12C10.97 13.93 9.38 15.04 7.84 15.04C6.3 15.04 5.05 13.68 5.05 12C5.05 10.32 6.3 8.96 7.84 8.96C9.38 8.96 10.97 10.07 12 12Z\"/>",
  "pop": "<path d=\"M12.5 4.5H6.5A2 2 0 0 0 4.5 6.5v11A2 2 0 0 0 6.5 19.5h11a2 2 0 0 0 2-2v-6\"/><path d=\"M10.5 13.5 19.5 4.5\"/><path d=\"M14.75 4.5h4.75v4.75\"/>",
  "edit": "<path d=\"M16.2 4.3a2.05 2.05 0 0 1 2.9 2.9L8.4 17.9l-3.9 1 1-3.9Z\"/><path d=\"m14.3 6.2 3.5 3.5\"/>",
  "save": "<path d=\"m4.75 12.5 4.75 4.75L19.25 7\"/>",
  "rename": "<rect x=\"2.75\" y=\"6\" width=\"18.5\" height=\"12\" rx=\"2.5\"/><path d=\"M12 8.5v7\"/><path d=\"M10.4 8.5h3.2M10.4 15.5h3.2\"/><path d=\"M5.75 12h3M15.25 12h3\"/>",
  "copy-path": "<rect x=\"8.5\" y=\"3.5\" width=\"12\" height=\"12\" rx=\"2\"/><path d=\"M15.5 18.5a2 2 0 0 1-2 2h-8a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2\"/><path d=\"m12.6 11.4 3.8-3.8\"/>",
  "cabinet-info": "<rect x=\"4.5\" y=\"3.5\" width=\"15\" height=\"17\" rx=\"2\"/><path d=\"M4.5 12h15\"/><path d=\"M10 7.75h4M10 16.25h4\"/>",
  "more": "<circle cx=\"5.5\" cy=\"12\" r=\"1.6\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"12\" cy=\"12\" r=\"1.6\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"18.5\" cy=\"12\" r=\"1.6\" fill=\"currentColor\" stroke=\"none\"/>",
  "search": "<circle cx=\"10.75\" cy=\"10.75\" r=\"6.25\"/><path d=\"m15.5 15.5 4.5 4.5\"/>",
  "rail": "<rect x=\"3.5\" y=\"4.5\" width=\"17\" height=\"15\" rx=\"2.5\"/><path d=\"M9.5 4.5v15\"/>",
  "plus": "<path d=\"M12 5v14M5 12h14\"/>",
  "folder": "<path d=\"M3.5 7a2 2 0 0 1 2-2h3.8l2 2.2h7.2a2 2 0 0 1 2 2v8.3a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2Z\"/>",
  "open": "<path d=\"M3.5 17.5V7a2 2 0 0 1 2-2h3.8l2 2.2h6.2a2 2 0 0 1 2 2v1.3\"/><path d=\"M3.5 17.5 6 11.8a2 2 0 0 1 1.8-1.3h11.4a1.4 1.4 0 0 1 1.3 1.9l-2 5.3a2 2 0 0 1-1.9 1.3H5a1.5 1.5 0 0 1-1.5-1.5Z\"/>",
  "doc": "<path d=\"M13.5 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9Z\"/><path d=\"M13.5 3.5V9H19\"/><path d=\"M8.5 13h7M8.5 16.5h4.5\"/>",
  "pin": "<path d=\"M9 4h6M10 4v5.5L7 13v1.5h10V13l-3-3.5V4\"/><path d=\"M12 14.5V20\"/>",
  "trash": "<path d=\"M4.5 6.5h15M9.5 6.5V4.5h5v2\"/><path d=\"m6.5 6.5 1 12.2a1.8 1.8 0 0 0 1.8 1.6h5.4a1.8 1.8 0 0 0 1.8-1.6l1-12.2\"/><path d=\"M10.2 10.5v6M13.8 10.5v6\"/>",
  "decorate": "<path d=\"M12 3.5a8.5 8.5 0 0 0 0 17c1.4 0 2-1 1.6-2.1-.5-1.4.4-2.6 1.9-2.6h1.6a3.4 3.4 0 0 0 3.4-3.4c0-5-3.8-8.9-8.5-8.9Z\"/><circle cx=\"7.8\" cy=\"11.5\" r=\".9\"/><circle cx=\"10.5\" cy=\"7.6\" r=\".9\"/><circle cx=\"15.2\" cy=\"8.2\" r=\".9\"/>",
  "eye": "<path d=\"M2.8 12S6.2 5.8 12 5.8 21.2 12 21.2 12 17.8 18.2 12 18.2 2.8 12 2.8 12Z\"/><circle cx=\"12\" cy=\"12\" r=\"2.8\"/>",
  "eye-off": "<path d=\"M9.8 6.1A9 9 0 0 1 12 5.8c5.8 0 9.2 6.2 9.2 6.2a16 16 0 0 1-2.6 3.3M6.4 7.4C4.1 9 2.8 12 2.8 12s3.4 6.2 9.2 6.2a9 9 0 0 0 4.6-1.3\"/><path d=\"m4 4 16 16\"/>",
  "h1": "<path d=\"M4.5 6v12M12 6v12M4.5 12H12\"/><path d=\"m16.5 10.5 2.5-1.8V18\"/>",
  "h2": "<path d=\"M4 6v12M11 6v12M4 12h7\"/><path d=\"M15.5 10.6a2.4 2.4 0 0 1 4.6.8c0 2.3-4.6 3.8-4.6 6.6h4.8\"/>",
  "h3": "<path d=\"M4 6v12M11 6v12M4 12h7\"/><path d=\"M15.6 9.2h4.4l-2.4 3.4a2.7 2.7 0 1 1-2 4.6\"/>",
  "bold": "<path d=\"M7 5h5.5a3.5 3.5 0 0 1 0 7H7ZM7 12h6.5a3.5 3.5 0 0 1 0 7H7Z\"/>",
  "italic": "<path d=\"M10 5h8M6 19h8M14 5l-4 14\"/>",
  "code": "<path d=\"m8.5 7.5-4.5 4.5 4.5 4.5M15.5 7.5 20 12l-4.5 4.5M13.2 5.5l-2.4 13\"/>",
  "quote": "<path d=\"M5 18v-6.5A5.5 5.5 0 0 1 10 6M5 12.5h5V18H5ZM14 18v-6.5a5.5 5.5 0 0 1 5-5.5M14 12.5h5V18h-5Z\"/>",
  "ul": "<path d=\"M9.5 6.5H20M9.5 12H20M9.5 17.5H20\"/><circle cx=\"5\" cy=\"6.5\" r=\"1\" fill=\"currentColor\"/><circle cx=\"5\" cy=\"12\" r=\"1\" fill=\"currentColor\"/><circle cx=\"5\" cy=\"17.5\" r=\"1\" fill=\"currentColor\"/>",
  "ol": "<path d=\"M10.5 6.5H20M10.5 12H20M10.5 17.5H20\"/><path d=\"M4.5 5.5 6 4.5V9M4.3 14.6a1.6 1.6 0 0 1 3 .6c0 1.4-3 2.4-3 4h3.2\"/>",
  "hr": "<path d=\"M4 12h16\"/><path d=\"M8 6.5h8M8 17.5h8\" opacity=\".45\"/>",
  "link": "<path d=\"M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1\"/><path d=\"M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1\"/>",
  "up": "<path d=\"M12 19V5M6 11l6-6 6 6\"/>",
  "keyboard": "<rect x=\"3\" y=\"6\" width=\"18\" height=\"12\" rx=\"2.5\"/><path d=\"M7 10h.01M10.3 10h.01M13.7 10h.01M17 10h.01M8 14h8\"/>",
  "cut": "<circle cx=\"6.5\" cy=\"17.5\" r=\"2.5\"/><circle cx=\"17.5\" cy=\"17.5\" r=\"2.5\"/><path d=\"M8.3 15.7 18 4M15.7 15.7 6 4\"/>",
  "copy": "<rect x=\"8.5\" y=\"8.5\" width=\"11\" height=\"11\" rx=\"2\"/><path d=\"M15.5 8.5v-2a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2\"/>",
  "paste": "<rect x=\"5.5\" y=\"5\" width=\"13\" height=\"15.5\" rx=\"2\"/><path d=\"M9 5V3.8h6V5\"/><path d=\"M9 11h6M9 14.5h4\"/>",
  "select": "<path d=\"M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16\"/><path d=\"M8.5 10.5h7M8.5 13.5h4.5\"/>",
  "spell": "<path d=\"m4 14 3.5-9 3.5 9M5.2 11h4.6\"/><path d=\"m12.5 16 2.8 2.8L20.5 13\"/>",
  "book": "<path d=\"M5 5.5A2 2 0 0 1 7 3.5h11.5v14H7a2 2 0 0 0-2 2Z\"/><path d=\"M5 19.5a1 1 0 0 0 1 1h12.5\"/><path d=\"M11.8 7.5v6M8.8 10.5h6\"/>",
  "image": "<rect x=\"3.5\" y=\"4.5\" width=\"17\" height=\"15\" rx=\"2.5\"/><circle cx=\"9\" cy=\"9.5\" r=\"1.5\"/><path d=\"m4 17 5-4.5 4 3.5 3-2.5 4 3.5\"/>",
  "clear": "<path d=\"M6.5 6.5l11 11M17.5 6.5l-11 11\"/>",
  "reset": "<path d=\"M4.5 12a7.5 7.5 0 1 0 2.3-5.4\"/><path d=\"M4.5 4.5v4h4\"/>",
  "export": "<path d=\"M12 4v11M7.5 10.5 12 15l4.5-4.5\"/><path d=\"M5 16.5v2a1.5 1.5 0 0 0 1.5 1.5h11a1.5 1.5 0 0 0 1.5-1.5v-2\"/>",
  "chevron": "<path d=\"m9 6 6 6-6 6\"/>"
};
  var NS = "http://www.w3.org/2000/svg";
  function icon(name, cls) {
    var s = document.createElementNS(NS, "svg");
    s.setAttribute("class", cls || "rw-ic");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("fill", "none");
    s.setAttribute("stroke", "currentColor");
    s.setAttribute("stroke-width", "2");
    s.setAttribute("stroke-linecap", "round");
    s.setAttribute("stroke-linejoin", "round");
    s.setAttribute("aria-hidden", "true");
    s.setAttribute("focusable", "false");
    s.innerHTML = ICONS[name] || "";
    return s;
  }

  // ---------- tooltip: never the browser's own ----------
  var tipEl = document.getElementById("rwTip");
  var tipFor = null;
  var tipTimer = 0;
  function adopt(el) {
    if (!el || el.nodeType !== 1 || !el.hasAttribute("title")) return;
    var t = el.getAttribute("title");
    el.removeAttribute("title");
    if (!t) return;
    if (!el.hasAttribute("data-tip") || el.hasAttribute("data-tip-adopted")) {
      el.setAttribute("data-tip", t);
      el.setAttribute("data-tip-adopted", "");
    }
  }
  function sweep(root) {
    if (!root || root.nodeType !== 1) return;
    adopt(root);
    var all = root.querySelectorAll("[title]");
    for (var i = 0; i < all.length; i++) adopt(all[i]);
  }
  function setTip(el, text) {
    if (!el) return;
    el.setAttribute("data-tip", text);
    el.setAttribute("aria-label", text);
    if (tipFor === el && !tipEl.hidden) showTip(el);
  }
  function hideTip() {
    clearTimeout(tipTimer);
    tipFor = null;
    tipEl.hidden = true;
  }
  function showTip(el) {
    var text = el.getAttribute("data-tip");
    if (!text || !document.contains(el) || !el.getClientRects().length) { hideTip(); return; }
    tipEl.textContent = "";
    var s = document.createElement("span");
    s.textContent = text;
    tipEl.appendChild(s);
    var k = el.getAttribute("data-key");
    if (k) {
      var kb = document.createElement("kbd");
      kb.textContent = k;
      tipEl.appendChild(kb);
    }
    tipEl.hidden = false;
    var r = el.getBoundingClientRect();
    var b = tipEl.getBoundingClientRect();
    var x = Math.max(8, Math.min(r.left + r.width / 2 - b.width / 2, window.innerWidth - b.width - 8));
    var y = r.bottom + 7;
    if (y + b.height > window.innerHeight - 8) y = Math.max(8, r.top - b.height - 7);
    tipEl.style.left = Math.round(x) + "px";
    tipEl.style.top = Math.round(y) + "px";
  }
  function want(el, wait) {
    if (el === tipFor) return;
    hideTip();
    if (!el) return;
    tipFor = el;
    tipTimer = setTimeout(function () { if (tipFor === el) showTip(el); }, wait);
  }
  function tipTarget(t) {
    if (!t || !t.closest) return null;
    var el = t.closest("[data-tip]");
    if (!el || el.getAttribute("aria-expanded") === "true") return null;
    return el;
  }
  document.addEventListener("mouseover", function (e) { want(tipTarget(e.target), 380); });
  document.addEventListener("mouseout", function (e) {
    if (tipFor && (!e.relatedTarget || !tipFor.contains(e.relatedTarget))) hideTip();
  });
  document.addEventListener("focusin", function (e) {
    var el = tipTarget(e.target);
    if (el && el.matches && el.matches(":focus-visible")) want(el, 120);
  });
  document.addEventListener("focusout", hideTip);
  document.addEventListener("pointerdown", hideTip, true);
  document.addEventListener("keydown", hideTip, true);
  window.addEventListener("scroll", hideTip, true);
  window.addEventListener("blur", hideTip);

  // ---------- toast: one place, one duration, skin-styled ----------
  var toastEl = document.getElementById("rwToast");
  var toastTimer = 0;
  var TOAST_MS = 3600;
  function isHosted() {
    try {
      return !!(
        (window.RosewoodToast && window.RosewoodToast.hosted) ||
        document.documentElement.getAttribute("data-rosewood-hosted") === "true" ||
        (window.parent && window.parent !== window)
      );
    } catch (e) { return false; }
  }
  function toast(text, kind) {
    if (!text) return;
    var k = kind || "info";
    try { document.dispatchEvent(new CustomEvent("rw:toast", { detail: { rom: "cc.fnd", text: text, kind: k } })); } catch (err) {}
    if (isHosted()) {
      if (toastEl) toastEl.hidden = true;
      try {
        if (window.RosewoodToast && window.RosewoodToast.hosted && typeof window.RosewoodToast.show === "function") {
          window.RosewoodToast.show(text, { kind: k, source: "fileFIND" });
        } else if (window.parent && window.parent !== window) {
          window.parent.postMessage({ type: "rosewood:toast", message: text, kind: k, rom: "cc.fnd", source: "fileFIND" }, "*");
        }
      } catch (err) {}
      return;
    }
    toastEl.textContent = text;
    toastEl.classList.toggle("is-error", k === "error");
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.hidden = true; }, TOAST_MS);
  }

  // ---------- the shared spelling menu wears the same rows and icons ----------
  var SPELL_ICONS = { "Cut": "cut", "Copy": "copy", "Paste": "paste", "Select all": "select", "Add to dictionary": "book" };
  var extraIcons = {};
  function dressSpell(menu) {
    Array.prototype.forEach.call(menu.querySelectorAll("button"), function (b) {
      if (b.firstElementChild && b.firstElementChild.tagName.toLowerCase() === "svg") return;
      var label = (b.firstElementChild || b).textContent;
      var name = b.classList.contains("is-sug") ? "spell" : (SPELL_ICONS[label] || extraIcons[label] || "edit");
      b.insertBefore(icon(name), b.firstChild);
    });
    var prev = null;
    Array.prototype.forEach.call(menu.children, function (c) {
      if (c.tagName === "BUTTON" && c.disabled) return;
      if (c.classList.contains("dsc-spell-sep")) {
        c.hidden = !prev;
        if (!c.hidden) prev = c;
        return;
      }
      prev = c;
    });
    if (prev && prev.classList.contains("dsc-spell-sep")) prev.hidden = true;
  }

  sweep(document.body);
  new MutationObserver(function (records) {
    records.forEach(function (rec) {
      if (rec.type === "attributes") { adopt(rec.target); return; }
      for (var i = 0; i < rec.addedNodes.length; i++) {
        var n = rec.addedNodes[i];
        if (n.nodeType !== 1) continue;
        sweep(n);
        var menu = n.closest(".dsc-spell-menu");
        if (menu) dressSpell(menu);
      }
    });
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["title"] });

  window.RW = { icon: icon, setTip: setTip, hideTip: hideTip, toast: toast, spellIcons: extraIcons };
})();
