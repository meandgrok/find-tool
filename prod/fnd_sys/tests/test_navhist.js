"use strict";
var assert = require("assert");
var makeNavHist = require("./navhist.js").makeNavHist;

function place(id, scroll) { return { id: id, scroll: scroll || 0 }; }

var h = makeNavHist({ cap: 5 });
assert.strictEqual(h.current(), null);
assert.strictEqual(h.canBack(), false);
assert.strictEqual(h.canFwd(), false);
assert.strictEqual(h.back(), null);
assert.strictEqual(h.forward(), null);

h.push(place("a", 10));
assert.deepStrictEqual(h.current(), place("a", 10));
assert.strictEqual(h.canBack(), false);

// same place twice does not duplicate; scroll is updated
h.push(place("a", 40));
assert.strictEqual(h.length(), 1);
assert.deepStrictEqual(h.current(), place("a", 40));

h.push(place("b", 0));
h.push(place("c", 5));
assert.strictEqual(h.length(), 3);
assert.strictEqual(h.canBack(), true);
assert.strictEqual(h.canFwd(), false);

var backTo = h.back();
assert.deepStrictEqual(backTo, place("b", 0));
assert.strictEqual(h.canFwd(), true);
assert.deepStrictEqual(h.current(), place("b", 0));

// restoring must not push a new entry
h.setRestoring(true);
h.push(place("should-not-land"));
assert.strictEqual(h.length(), 3);
assert.deepStrictEqual(h.current(), place("b", 0));
h.setRestoring(false);

var fwd = h.forward();
assert.deepStrictEqual(fwd, place("c", 5));
h.back(); // at b
h.push(place("d", 1)); // truncates forward (c)
assert.strictEqual(h.length(), 3); // a, b, d
assert.strictEqual(h.canFwd(), false);
assert.deepStrictEqual(h.current(), place("d", 1));
assert.deepStrictEqual(h.back(), place("b", 0));
assert.deepStrictEqual(h.forward(), place("d", 1));

// cap: keep the newest 5
var c = makeNavHist({ cap: 5 });
["1","2","3","4","5","6","7"].forEach(function (id) { c.push(place(id)); });
assert.strictEqual(c.length(), 5);
assert.deepStrictEqual(c.current().id, "7");
assert.deepStrictEqual(c.snapshot().stack.map(function (p) { return p.id; }), ["3","4","5","6","7"]);

// snapshot / load (per-mindset stacks)
var snap = h.snapshot();
var h2 = makeNavHist({ cap: 100 });
h2.load(snap);
assert.deepStrictEqual(h2.current(), h.current());
assert.strictEqual(h2.length(), h.length());
assert.strictEqual(h2.index(), h.index());
h2.clear();
assert.strictEqual(h2.current(), null);
h2.load({ stack: "bad" });
assert.strictEqual(h2.length(), 0);

// replace seeds and updates without growing
var r = makeNavHist();
r.replace(place("seed", 3));
assert.strictEqual(r.length(), 1);
r.replace(place("seed", 9));
assert.strictEqual(r.length(), 1);
assert.strictEqual(r.current().scroll, 9);
r.push(place("next"));
assert.strictEqual(r.length(), 2);

// ignore scroll in equality
var s = makeNavHist();
s.push({ deck: "d", path: ["bin"], pick: "card.rosedoc", scroll: 0 });
s.push({ deck: "d", path: ["bin"], pick: "card.rosedoc", scroll: 80 });
assert.strictEqual(s.length(), 1);
s.push({ deck: "d", path: ["bin"], pick: "other.rosedoc", scroll: 80 });
assert.strictEqual(s.length(), 2);

console.log("ok " + module.filename);
