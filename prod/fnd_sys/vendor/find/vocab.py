"""FIND vocabulary: what is actually used across the index, with counts.

Built from one index snapshot (so it refreshes with the index). Counts are per document
(a rosedoc and its cab notes count once). Hidden pages and locked rooms are already out of
the index; secret-looking field names (codewords, passwords, tokens) are never collected.

    v = Vocab.build(rows, codeword_keys)
    v.overview()                         # field names (count, inferred type), top tags, crates, ...
    v.suggest("field", "mas")            # field names, prefix/fuzzy ranked by frequency
    v.suggest("field:masks present", "")  # that field's used values
    v.suggest("tag", "ro")
"""
from __future__ import annotations

import re
from collections import Counter

FACETS = ("field", "tag", "crate", "cite", "author", "creator", "type", "kind", "in", "word", "ext")
SECRET_RE = re.compile(r"(codeword|password|passphrase|passwd|secret|token|api[_ -]?key|private[_ -]?key|^pass$|^pin$)", re.I)
ISO_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?([T ][\d:.]+Z?)?$")
EPOCH_RE = re.compile(r"^\d{9,11}(\.\d+)?$")
NUM_RE = re.compile(r"^[-+]?\d+(\.\d+)?$")
TIMEISH = re.compile(r"(date|time|at$|^at|created|modified|made|stamp|when|day|due|born|died)", re.I)
MAX_VALUE_LEN = 120
TOP_VALUES = 400


def _infer(label: str, values: Counter) -> dict:
    """date / number only when the used values clearly are; else text."""
    vals = [v for v in values if v]
    total = sum(values[v] for v in vals)
    if not vals or not total:
        return {"type": "text"}
    def share(pred) -> float:
        return sum(values[v] for v in vals if pred(v)) / total
    if share(lambda v: bool(ISO_RE.match(v))) >= 0.9:
        dates = sorted(v[:10] for v in vals if ISO_RE.match(v))
        return {"type": "date", "min": dates[0], "max": dates[-1]}
    if TIMEISH.search(label) and share(lambda v: bool(EPOCH_RE.match(v))) >= 0.9:
        import time
        ts = sorted(float(v) for v in vals if EPOCH_RE.match(v))
        f = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))  # noqa: E731
        return {"type": "date", "epoch": True, "min": f(ts[0]), "max": f(ts[-1])}
    if share(lambda v: bool(NUM_RE.match(v))) >= 0.9:
        nums = sorted(float(v) for v in vals if NUM_RE.match(v))
        return {"type": "number", "min": nums[0], "max": nums[-1]}
    return {"type": "text"}


def rank(cands: Counter, q: str, limit: int = 12) -> list[tuple[str, int]]:
    """exact, prefix, word-prefix, substring, then fuzzy (letters in order); most used first in each."""
    q = (q or "").strip().lower()
    if not q:
        return sorted(cands.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    out = []
    for name, n in cands.items():
        low = name.lower()
        if low == q:
            s = 0
        elif low.startswith(q):
            s = 1
        elif any(w.startswith(q) for w in re.split(r"[\s_./:-]+", low)):
            s = 2
        elif q in low:
            s = 3
        else:
            it = iter(low)
            if not all(c in it for c in q):
                continue
            s = 4
        out.append((s, -n, len(name), name, n))
    out.sort()
    return [(name, n) for _s, _n, _l, name, n in out[:limit]]


class Vocab:
    def __init__(self):
        self.c: dict[str, Counter] = {f: Counter() for f in FACETS}
        self.values: dict[str, Counter] = {}
        self.docs = 0
        self._types: dict[str, dict] = {}

    @classmethod
    def build(cls, rows, codeword_keys=()) -> "Vocab":
        v = cls()
        cw = {str(k).lower() for k in codeword_keys}
        seen = set()
        for r, x in rows:
            if r.get("hidden") or r.get("note_id"):
                continue
            doc = x.get("view") or x.get("path") or r.get("address")
            if doc in seen:
                continue
            seen.add(doc)
            v.docs += 1
            for label, vals in (x.get("fields") or {}).items():
                label = str(label).strip().lower()
                if not label or label in cw or SECRET_RE.search(label):
                    continue
                v.c["field"][label] += 1
                bucket = v.values.setdefault(label, Counter())
                for val in set(vals or []):
                    val = str(val).strip()
                    if val and len(val) <= MAX_VALUE_LEN:
                        bucket[val] += 1
            for t in set(x.get("tags") or []) | set(x.get("pins") or []):
                v.c["tag"][t] += 1
            for c in {x.get("crate") or r.get("crate")} | set(x.get("crate_refs") or []):
                if c:
                    v.c["crate"][c] += 1
            cites = set(x.get("cites") or [])
            if x.get("code"):
                cites.add(x["code"])
            for c in cites:
                v.c["cite"][c] += 1
            for a in set(x.get("author") or []):
                v.c["author"][a] += 1
            for a in set((x.get("fields") or {}).get("creator") or []):
                v.c["creator"][a] += 1
            for t in set(x.get("type") or []):
                v.c["type"][t] += 1
            v.c["kind"][x.get("kind") or "page"] += 1
            for name in {x.get("src"), r.get("host"), x.get("bin")}:
                if name:
                    v.c["in"][str(name).lower()] += 1
            for w in set(x.get("words") or []):
                v.c["word"][w] += 1
            if x.get("ext"):
                v.c["ext"][x["ext"].lstrip(".")] += 1
        for label, vals in v.values.items():  # keep the most used values per field
            if len(vals) > TOP_VALUES:
                v.values[label] = Counter(dict(vals.most_common(TOP_VALUES)))
        return v

    def field_type(self, label: str) -> dict:
        label = label.strip().lower()
        if label not in self._types:
            self._types[label] = _infer(label, self.values.get(label) or Counter())
        return self._types[label]

    def suggest(self, facet: str, q: str = "", limit: int = 12) -> dict:
        """facet: one of FACETS, or 'field:<label>' / 'values:<label>' for one field's used values."""
        facet = (facet or "").strip()
        low = facet.lower()
        if low.startswith(("field:", "values:")):
            label = facet.split(":", 1)[1].strip().lower()
            if label in ("author", "creator", "type", "kind") and label not in self.values:
                cands = self.c[label]
            else:
                cands = self.values.get(label) or Counter()
            return {"facet": "values", "field": label, "n": self.c["field"].get(label, 0), **self.field_type(label),
                    "items": [{"value": k, "n": n} for k, n in rank(cands, q, limit)]}
        if low not in self.c:
            return {"facet": low, "items": []}
        items = [{"value": k, "n": n} for k, n in rank(self.c[low], q, limit)]
        if low == "field":
            for it in items:
                it["type"] = self.field_type(it["value"])["type"]
        return {"facet": low, "items": items}

    def overview(self, top: int = 25) -> dict:
        out = {"docs": self.docs, "counts": {f: len(self.c[f]) for f in FACETS}}
        out["fields"] = [{"name": k, "n": n, **self.field_type(k)} for k, n in self.c["field"].most_common(top * 4)]
        for f in FACETS:
            if f != "field":
                out[f] = [{"value": k, "n": n} for k, n in self.c[f].most_common(top)]
        return out
