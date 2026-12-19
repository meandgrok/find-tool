"""FIND query language (AO3-style advanced search on top of DEVOPS's plain search).

Plain text works exactly like DEVOPS: words must all appear, "quoted phrase" is one term.
Anything below turns on the advanced engine; nothing is applied when it is not used.

  -word  -"a phrase"          leave out results containing it
  #tag   -#tag   tag:x        include / exclude a tag (fm tags:, body #hashes, CU pins)
  ^EN-gideon  cite:OT-001     cites of a code or anything under it (every codebay bank, glass too)
  $word  word:x               pages using a $dictionary word
  crate:B2101C59...           pages carrying, citing or showing that crate
  in:devops,kd1  -in:gtd      sources / DEVOPS hosts / bins
  is:chip  -is:note           result types: page rosedoc skydoc note chip txt code bank
  ext:sky                     file type
  author:x  creator:x  type:x  kind:x   front matter / cab fields
  field:label=value  field:"two words"="a, b"  -field:label   any meta or cab field (value optional)
  field:pages=>10  field:logged=2026-01..2026-03   number / date ranges (a..b, >a, <b)
  modified:2026-10-01..2026-11-01   modified:>2026-10-01   created:<2026-01-01
  match:any  sort:title|modified|oldest|relevance

Quoting: a value with a comma, space, '=' or quote goes in "double quotes" (\\" and \\\\ inside);
it stays one value everywhere (typed query, URL params, advanced panel). term() writes it.

URL params do the same (the advanced panel writes them): q, match, sort, in, xin, is, xis, tag,
xtag, cite, word, crate, field, xfield, exclude, author, creator, type, kind, ext,
mod_from, mod_to, made_from, made_to, plain=1 (exact DEVOPS answer, no operators).
field / xfield may repeat (one condition each): field=mood%3D%22storm%2C+then+calm%22
"""
from __future__ import annotations

import re
import time
from datetime import datetime

TERM_RE = re.compile(r'(-?)([A-Za-z_]+:)?"([^"]+)"(=\S*)?|(\S+)')  # quote-aware tokens
QUOTED = r'"(?:[^"\\]|\\.)*"'
# key:"x"=..., key:a="b, c", key:"a"="b c": an operator token whose value carries quoted parts (spaces/commas inside)
KINDS = ("page", "rosedoc", "skydoc", "note", "chip", "txt", "code", "bank")
SORTS = ("relevance", "title", "modified", "oldest")
FIELD_KEYS = {"author", "creator", "type", "kind"}
ALL_KEYS = {"tag", "cite", "word", "crate", "in", "is", "ext", "field", "modified", "created", "match", "sort"} | FIELD_KEYS
KEYQ_RE = re.compile(r'(?<!\S)(-?)(' + "|".join(sorted(ALL_KEYS)) + r'):((?:[^\s"]*' + QUOTED + r')+[^\s"]*)(?=\s|$)', re.I)


def unquote(raw: str) -> str:
    """Drop the double quotes of every quoted part and resolve \\" and \\\\ inside them."""
    out, i, q = [], 0, False
    while i < len(raw):
        c = raw[i]
        if c == '"':
            q = not q
        elif c == "\\" and q and i + 1 < len(raw):
            i += 1
            out.append(raw[i])
        else:
            out.append(c)
        i += 1
    return "".join(out)


def quote(v: str, force: bool = False) -> str:
    """A value as one safe piece: quoted (with \\ and \" escaped) when it holds a comma, quote, space or '='."""
    v = str(v)
    if force or not v or any(c in v for c in ',"\\ \t=') or v != v.strip():
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return v


def term(key: str, value: str, neg: bool = False, label: str = "") -> str:
    """Query text for one operator; parse() reads it back to the same value (round-trip)."""
    lead = "-" if neg else ""
    if key == "field":
        return lead + "field:" + quote(label) + ("=" + quote(value) if value else "")
    return lead + key + ":" + quote(value)


def empty() -> dict:
    return {
        "terms": [], "not_terms": [], "tags": [], "not_tags": [], "cites": [], "not_cites": [],
        "words": [], "crates": [], "in": [], "not_in": [], "is": [], "not_is": [], "ext": [],
        "fields": [], "modified": None, "created": None, "match": "all", "sort": "relevance",
        "advanced": False,
    }


def _date(raw: str, end: bool = False) -> float | None:
    s = (raw or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m", "%Y"):
        try:
            d = datetime.strptime(s, fmt)
        except ValueError:
            continue
        if end:
            if fmt == "%Y":
                d = d.replace(year=d.year + 1)
            elif fmt == "%Y-%m":
                d = d.replace(year=d.year + (d.month == 12), month=d.month % 12 + 1)
            else:
                return time.mktime(d.timetuple()) + 86400
            return time.mktime(d.timetuple())
        return time.mktime(d.timetuple())
    return None


def date_range(raw: str) -> tuple[float | None, float | None] | None:
    s = (raw or "").strip()
    if not s:
        return None
    if ".." in s:
        a, b = s.split("..", 1)
        rng = (_date(a), _date(b, end=True))
    elif s[:1] == ">":
        rng = (_date(s[1:].lstrip("=")), None)
    elif s[:1] == "<":
        rng = (None, _date(s[1:].lstrip("=")))
    else:
        rng = (_date(s), _date(s, end=True))
    return rng if rng != (None, None) else None


def split_eq(raw: str) -> tuple[str, str]:
    """'label=value' split on the first '=' outside quotes, each side unquoted."""
    q, i = False, 0
    while i < len(raw):
        c = raw[i]
        if c == '"':
            q = not q
        elif c == "\\" and q:
            i += 1
        elif c == "=" and not q:
            return unquote(raw[:i]).strip(), unquote(raw[i + 1:]).strip()
        i += 1
    return unquote(raw).strip(), ""


def split_list(raw: str, keep: bool = False) -> list[str]:
    """Split on commas outside double quotes; quoted parts stay whole (quotes removed, escapes
    resolved; keep=True leaves the quotes for a second split, e.g. split_eq)."""
    out, cur, q, i = [], [], False, 0
    s = str(raw or "")
    while i < len(s):
        c = s[i]
        if c == '"':
            q = not q
            cur.append(c)
        elif c == "\\" and q and i + 1 < len(s):
            cur.append(c + s[i + 1])
            i += 1
        elif c == "," and not q:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur))
    if keep:
        return [x.strip() for x in out if x.strip()]
    return [p for p in (unquote(x.strip()).strip() for x in out) if p]


def _csv(raw) -> list[str]:
    out: list[str] = []
    for v in (raw if isinstance(raw, (list, tuple)) else [raw]):
        out += split_list(str(v or ""))
    return out


def _one(params: dict, key: str) -> str:
    v = params.get(key)
    if isinstance(v, (list, tuple)):
        v = v[0] if v else ""
    return str(v or "")


NUM_RE = re.compile(r"^[-+]?\d+(?:\.\d+)?$")


def field_range(value: str):
    """'a..b', '>a', '<b' (also >=, <=) -> (kind, lo, hi) with kind 'num' or 'date'; anything else -> None."""
    s = (value or "").strip()
    if ".." in s:
        a, b = (x.strip() for x in s.split("..", 1))
    elif s[:1] == ">":
        a, b = s[1:].lstrip("=").strip(), ""
    elif s[:1] == "<":
        a, b = "", s[1:].lstrip("=").strip()
    else:
        return None
    if not (a or b):
        return None
    if all(NUM_RE.match(x) for x in (a, b) if x) and not any(re.match(r"^\d{4}-", x) for x in (a, b) if x):
        return ("num", float(a) if a else None, float(b) if b else None)
    lo, hi = (_date(a) if a else None), (_date(b, end=True) if b else None)
    if (a and lo is None) or (b and hi is None):
        return None
    return ("date", lo, hi)


def _add_field(spec: dict, label: str, value: str, neg: bool) -> None:
    label = (label or "").strip().lower()
    if label:
        spec["fields"].append((label, (value or "").strip().lower(), neg))


def _u16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def _op(src: str, a: int, b: int) -> dict:
    """One typed operator: its text plus where it sits (code points, and UTF-16 units for the browser)."""
    return {"raw": src[a:b], "start": a, "end": b, "u16": [_u16(src[:a]), _u16(src[:b])]}


def parse(q: str, params: dict | None = None, plain: bool = False) -> dict:
    """q text + optional URL params -> spec. plain=True: DEVOPS rules only (no operators)."""
    spec = empty()
    params = params or {}
    if plain or _one(params, "plain") in ("1", "true", "yes"):
        spec["plain"] = True
        spec["raw"] = q or ""
        return spec
    words: list[str] = []
    q = q or ""
    src = q
    ops: list[tuple[int, int]] = []  # typed operator tokens (spans in q) -> filter chips in the UI
    if '"' in q:  # operator tokens with quoted values (commas / spaces inside) come out whole
        def keyq(m):
            key, neg = m.group(2).lower(), m.group(1) == "-"
            if key == "field":
                lab, val = split_eq(m.group(3))
                spec["advanced"] = True
                _add_field(spec, lab, val, neg)
            else:
                _apply(spec, key, unquote(m.group(3)), neg)
            ops.append(m.span())
            return " " * (m.end() - m.start())  # same length: later spans still index the typed text
        q = KEYQ_RE.sub(keyq, q)
    for m in TERM_RE.finditer(q):
        if m.group(3) is not None:  # quoted (maybe -"x" or key:"x")
            neg, key, val = m.group(1) == "-", (m.group(2) or "")[:-1].lower(), m.group(3) + (m.group(4) or "")
            if key and key in ALL_KEYS:
                _apply(spec, key, val, neg)
                ops.append(m.span())
            elif neg:
                spec["not_terms"].append(val)
                spec["advanced"] = True
                ops.append(m.span())
            else:
                words.append('"' + val + '"')
            continue
        tok = m.group(5)
        neg = tok.startswith("-") and len(tok) > 1
        body = tok[1:] if neg else tok
        if body[:1] == "#" and len(body) > 1:
            _apply(spec, "tag", body[1:], neg)
        elif body[:1] == "^" and len(body) > 1:
            _apply(spec, "cite", body[1:], neg)
        elif body[:1] == "$" and len(body) > 1 and body[1:2].isalpha():
            _apply(spec, "word", body[1:], neg)
        elif ":" in body and body.split(":", 1)[0].lower() in ALL_KEYS and body.split(":", 1)[1]:
            k, v = body.split(":", 1)
            _apply(spec, k.lower(), v, neg)
        elif neg:
            spec["not_terms"].append(body)
            spec["advanced"] = True
        else:
            words.append(tok)
            continue
        ops.append(m.span())
    spec["text"] = " ".join(words)
    spec["ops"] = [_op(src, a, b) for a, b in sorted(ops)]
    # URL params (advanced panel)
    for key, pkey, neg in (("tag", "tag", False), ("tag", "xtag", True), ("cite", "cite", False),
                           ("word", "word", False), ("crate", "crate", False), ("in", "in", False),
                           ("in", "xin", True), ("is", "is", False), ("is", "xis", True), ("ext", "ext", False),
                           ("author", "author", False), ("creator", "creator", False), ("type", "type", False),
                           ("kind", "kind", False)):
        for v in _csv(params.get(pkey)):
            _apply(spec, key, v, neg)
    for pkey, neg in (("field", False), ("xfield", True)):
        raw = params.get(pkey)
        for v in (raw if isinstance(raw, (list, tuple)) else [raw]):
            for piece in split_list(str(v or ""), keep=True):
                lab, val = split_eq(piece)
                if lab:
                    spec["advanced"] = True
                    _add_field(spec, lab, val, neg)
    for v in _csv(params.get("exclude")):
        spec["not_terms"].append(v)
        spec["advanced"] = True
    mf, mt = _one(params, "mod_from"), _one(params, "mod_to")
    if mf or mt:
        _apply(spec, "modified", (mf + ".." + mt) if (mf and mt) else (">" + mf if mf else "<" + mt), False)
    cf, ct = _one(params, "made_from"), _one(params, "made_to")
    if cf or ct:
        _apply(spec, "created", (cf + ".." + ct) if (cf and ct) else (">" + cf if cf else "<" + ct), False)
    if _one(params, "match").lower() == "any":
        _apply(spec, "match", "any", False)
    if _one(params, "sort").lower() in SORTS and _one(params, "sort").lower() != "relevance":
        _apply(spec, "sort", _one(params, "sort"), False)
    return spec


def _apply(spec: dict, key: str, val: str, neg: bool) -> None:
    val = (val or "").strip()
    if not val:
        return
    spec["advanced"] = True
    if key == "tag":
        spec["not_tags" if neg else "tags"].append(val)
    elif key == "cite":
        spec["not_cites" if neg else "cites"].append(val.lstrip("^"))
    elif key == "word":
        spec["words"].append(val.lstrip("$").lower())
    elif key == "crate":
        spec["crates"].append(val)
    elif key == "in":
        spec["not_in" if neg else "in"].extend(v.lower() for v in _csv(val))
    elif key == "is":
        spec["not_is" if neg else "is"].extend(v.lower() for v in _csv(val))
    elif key == "ext":
        spec["ext"].extend("." + v.lower().lstrip(".") for v in _csv(val))
    elif key in FIELD_KEYS:
        _add_field(spec, key, val, neg)
    elif key == "field":
        lab, _, v = val.partition("=")
        _add_field(spec, lab, v, neg)
    elif key in ("modified", "created"):
        spec[key] = date_range(val)
    elif key == "match":
        spec["match"] = "any" if val.lower() == "any" else "all"
    elif key == "sort":
        spec["sort"] = val.lower() if val.lower() in SORTS else "relevance"
