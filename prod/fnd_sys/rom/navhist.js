/* NAVHIST 20261120: in-app back/forward stack. Does not touch window.history. */
(function (root) {
  "use strict";

  function clone(v) {
    return v == null ? v : JSON.parse(JSON.stringify(v));
  }

  function defaultKey(place, ignore) {
    if (!place || typeof place !== "object") return String(place);
    var skip = {};
    (ignore || ["scroll", "listScroll"]).forEach(function (k) { skip[k] = true; });
    var copy = {};
    Object.keys(place).sort().forEach(function (k) {
      if (!skip[k]) copy[k] = place[k];
    });
    return JSON.stringify(copy);
  }

  function makeNavHist(opts) {
    opts = opts || {};
    var cap = Math.max(1, +opts.cap || 100);
    var ignore = opts.ignore || ["scroll", "listScroll"];
    var keyFn = typeof opts.key === "function" ? opts.key : function (p) { return defaultKey(p, ignore); };
    var stack = [];
    var idx = -1;
    var restoring = false;

    function current() { return idx >= 0 ? stack[idx] : null; }
    function canBack() { return idx > 0; }
    function canFwd() { return idx >= 0 && idx < stack.length - 1; }

    function push(place) {
      if (restoring || place == null) return current();
      var next = clone(place);
      var cur = current();
      if (cur && keyFn(cur) === keyFn(next)) {
        stack[idx] = next;
        return stack[idx];
      }
      stack = stack.slice(0, idx + 1);
      stack.push(next);
      if (stack.length > cap) {
        var drop = stack.length - cap;
        stack = stack.slice(drop);
      }
      idx = stack.length - 1;
      return stack[idx];
    }

    function replace(place) {
      if (place == null) return current();
      var next = clone(place);
      if (idx < 0) {
        stack = [next];
        idx = 0;
        return stack[idx];
      }
      stack[idx] = next;
      return stack[idx];
    }

    function back() {
      if (!canBack()) return null;
      idx -= 1;
      return clone(stack[idx]);
    }

    function forward() {
      if (!canFwd()) return null;
      idx += 1;
      return clone(stack[idx]);
    }

    function snapshot() {
      return { stack: stack.map(clone), idx: idx };
    }

    function load(data) {
      if (!data || !Array.isArray(data.stack)) {
        stack = [];
        idx = -1;
        return;
      }
      stack = data.stack.map(clone);
      idx = +data.idx;
      if (!(idx >= -1 && idx < stack.length)) idx = stack.length - 1;
    }

    function clear() {
      stack = [];
      idx = -1;
    }

    function bindKeys(goBack, goFwd, isTyping) {
      function typing(target) {
        if (typeof isTyping === "function") return !!isTyping(target);
        var n = target;
        if (!n || !n.tagName) return false;
        var tag = n.tagName;
        return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || !!n.isContentEditable;
      }
      function fire(dir, ev) {
        if (typing(ev && ev.target)) return;
        if (dir < 0 && !canBack()) return;
        if (dir > 0 && !canFwd()) return;
        if (ev && ev.preventDefault) ev.preventDefault();
        if (dir < 0) goBack(); else goFwd();
      }
      function onKey(e) {
        if (!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
        if (e.key === "ArrowLeft" || e.key === "Left") fire(-1, e);
        else if (e.key === "ArrowRight" || e.key === "Right") fire(1, e);
      }
      var lastAux = 0;
      function onAux(e) {
        if (e.button !== 3 && e.button !== 4) return;
        var now = Date.now();
        if (now - lastAux < 80) return;
        lastAux = now;
        fire(e.button === 3 ? -1 : 1, e);
      }
      window.addEventListener("keydown", onKey);
      window.addEventListener("mouseup", onAux);
      window.addEventListener("auxclick", onAux);
      return function unbind() {
        window.removeEventListener("keydown", onKey);
        window.removeEventListener("mouseup", onAux);
        window.removeEventListener("auxclick", onAux);
      };
    }

    return {
      push: push,
      replace: replace,
      back: back,
      forward: forward,
      canBack: canBack,
      canFwd: canFwd,
      current: current,
      snapshot: snapshot,
      load: load,
      clear: clear,
      setRestoring: function (on) { restoring = !!on; },
      isRestoring: function () { return restoring; },
      length: function () { return stack.length; },
      index: function () { return idx; },
      key: keyFn,
      bindKeys: bindKeys
    };
  }

  var api = { makeNavHist: makeNavHist };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.makeNavHist = makeNavHist;
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this));
