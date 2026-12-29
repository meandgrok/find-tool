"""FIND: one search across DEVOPS, every codebay bank, and the cabinet bins.

    import find_engine
    eng = find_engine.Engine.from_yaml()           # sources.yaml beside this file
    eng.search("rose garden")                      # DEVOPS rules, every source that is on
    eng.search("#rose -thorn sort:modified", {"is": "chip"})
    eng.devops_search("rose garden")               # the exact DEVOPS answer (parity mode)

Read-only: nothing here writes, renames or creates anything under a source.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
for _p in (HERE, HERE.parent / "cabs" / "vendor"):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import devops_src  # noqa: E402
import query as fq  # noqa: E402
import sources as fs  # noqa: E402
import vocab as fv  # noqa: E402

REFRESH_SEC = 1.5  # same as DEVOPS search
CRATE_ANY_RE = re.compile(r"crate\.([0-9A-Fa-f]{16})")
DEF_RE = re.compile(r"\{\{def:([^}|]+)", re.I)
EPOCH_RE = re.compile(r"^\d{9,11}$")
DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
import unicodedata  # noqa: E402


def fold(text: str) -> str:
    """FND-H: lowercase with accents dropped (cafe = cafe with an accent, both ways).
    One character in, one character out, so highlight positions still line up with the shown text;
    a character whose fold is not exactly one character is kept as it is."""
    out = []
    for ch in text or "":
        if ch.isascii():
            out.append(ch.lower())
            continue
        d = unicodedata.normalize("NFD", ch)
        base = "".join(c for c in d if not unicodedata.combining(c))
        low = base.lower() if len(base) == 1 else ""
        out.append(low if len(low) == 1 else ch)
    return "".join(out)


_FOLD_KEYS = ("title_low", "addr_low", "meta_low", "body_low")


DEVOPS_KEYS = ("title", "title_marks", "address", "href", "host", "host_title", "crate", "snippet", "marks",
               "tier", "where", "subs", "also")


def _nc(p) -> str:
    try:
        return os.path.normcase(str(Path(p).resolve()))
    except OSError:
        return os.path.normcase(str(p))


def vkey(path: str) -> str:
    return hashlib.sha1(_nc(path).encode("utf-8")).hexdigest()[:16]


def _mt(p: Path) -> int:
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return 0


def _pkg_sig(pkg: Path) -> tuple:
    """mtime/size of everything a package row reads (top files + notes/*.chip)."""
    out = []
    for d in (pkg, pkg / "notes"):
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_file():
                        st = e.stat()
                        out.append((e.name, st.st_mtime_ns, st.st_size))
        except OSError:
            pass
    return tuple(sorted(out))


def _when(raw) -> float | None:
    s = str(raw or "").strip().strip("'\"")
    if not s:
        return None
    if EPOCH_RE.match(s):
        return float(s)
    m = DATE_RE.match(s)
    if m:
        return fq._date(m.group(1))
    return None


def _in_range(v: str, rng: tuple) -> bool:
    kind, lo, hi = rng
    s = str(v or "").strip()
    if kind == "num":
        try:
            n = float(s)
        except ValueError:
            return False
        return (lo is None or n >= lo) and (hi is None or n <= hi)
    t = _when(s)
    return t is not None and (lo is None or t >= lo) and (hi is None or t < hi)


def _on(s: dict) -> bool:
    """YAML 1.1 reads a bare `on:` key as True, so look for both spellings."""
    for k in ("on", True, "enabled"):
        if k in s:
            v = s[k]
            return v if isinstance(v, bool) else str(v).strip().lower() in ("on", "yes", "true", "1")
    return True


def _folded_row(row: dict) -> dict:
    """The row with its body folded (FND-H), so the snippet finds and marks an accented word for a plain query."""
    return dict(row, body_low=_folded(row)[3])


def _folded(row: dict) -> tuple:
    """(title, address, details, body) folded for matching; cached on the row while its text stays the same."""
    cur = tuple(row.get(k) or "" for k in _FOLD_KEYS)
    hit = row.get("_fold")
    if hit is None or hit[0] != cur:
        hit = (cur, tuple(fold(x) for x in cur))
        row["_fold"] = hit
    return hit[1]


class Source:
    def __init__(self, sid: str, kind: str, root: str, title: str = "", on: bool = True, note: str = ""):
        self.id = sid.strip().lower()
        self.kind = kind
        self.root = Path(root)
        self.title = title or sid
        self.on = on
        self.default_on = on  # what sources.yaml says; the user's toggle (state file) wins
        self.note = note


class Engine:
    def __init__(self, sources: list[Source], never: list[str] | None = None, devops_only: bool = False):
        self.background = False  # True: serve the last index while a fresh one builds (FIND server)
        self._norm: dict = {}
        self._rows: dict = {}  # parsed (row, x) per file / package, keyed by its mtimes
        """devops_only=True: DEVOPS's own rows and nothing else (the level-2 parity check)."""
        self.devops_only = devops_only
        self.sources = sources
        self.never = [_nc(p) for p in (never or [])]
        self._lock = threading.Lock()
        self._devops: dict[str, devops_src.Devops] = {}
        self._facts: dict[str, tuple] = {}     # path -> (mt, size, facts)
        self._folder: dict[str, tuple] = {}    # path -> (stamp, rows)
        self._snap = {"at": 0.0, "rows": [], "views": {}}
        self.state_path: Path | None = None  # the user's on/off choices (JSON), never sources.yaml
        self._prog = {"building": False, "src": "", "rows": 0}

    # ---------------------------------------------------------------- config
    @classmethod
    def from_yaml(cls, path: str | Path | None = None) -> "Engine":
        path = Path(path or os.environ.get("FIND_SOURCES") or (HERE / "sources.yaml"))
        obj = fs.load_yaml(path.read_text(encoding="utf-8-sig")) or {}
        srcs = []
        base = path.resolve().parent  # relative roots are read from the sources.yaml folder

        def _root(v) -> str:
            q = Path(str(v))
            return str(q if q.is_absolute() else (base / q).resolve())

        for s in obj.get("sources") or []:
            if not isinstance(s, dict) or not s.get("id") or not s.get("root"):
                continue
            rt = _root(s["root"])
            if fs.is_clasped_path(rt):
                continue
            srcs.append(Source(str(s["id"]), str(s.get("kind") or "folder"), rt,
                               str(s.get("title") or ""), _on(s), str(s.get("note") or "")))
        return cls(srcs, [_root(p) for p in (obj.get("never") or [])])

    @classmethod
    def from_connectors(cls, path: str | Path) -> "Engine":
        """Build an Engine from the shared .mypi/connectors.yaml folder registry."""
        p = Path(path)
        doc = fs.load_yaml(p.read_text(encoding="utf-8-sig")) if p.is_file() else {}
        if not isinstance(doc, dict):
            doc = {}
        srcs: list[Source] = []
        seen_real: set[str] = set()
        seen_ids: set[str] = set()
        for row in (doc.get("connectors") or []):
            if not isinstance(row, dict):
                continue
            raw_path = str(row.get("path") or "").strip()
            if not raw_path or fs.is_clasped_path(raw_path):
                continue
            root = Path(os.path.expandvars(os.path.expanduser(raw_path)))
            try:
                rk = os.path.normcase(os.path.realpath(str(root)))
            except OSError:
                rk = os.path.normcase(os.path.abspath(str(root)))
            if rk in seen_real:
                continue
            seen_real.add(rk)
            title = str(row.get("name") or root.name or row.get("id") or "folder").strip()
            sid = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(row.get("id") or title)).strip("-").lower() or "folder"
            base_sid = sid
            n = 2
            while sid in seen_ids:
                sid = f"{base_sid}-{n}"
                n += 1
            seen_ids.add(sid)
            srcs.append(Source(sid, "folder", str(root), title, True, ""))
        return cls(srcs, [])

    # ---------------------------------------------------------------- the user's on/off toggles
    def load_state(self, path: str | Path) -> None:
        """Apply saved on/off choices over sources.yaml's defaults. A missing or bad file changes nothing."""
        self.state_path = Path(path)
        try:
            saved = json.loads(self.state_path.read_text(encoding="utf-8")).get("on") or {}
        except (OSError, ValueError, AttributeError):
            saved = {}
        for s in self.sources:
            if isinstance(saved.get(s.id), bool):
                s.on = saved[s.id]

    def set_on(self, sid: str, on: bool) -> bool:
        """Turn one source on or off, remember it, and re-index behind the current answers."""
        src = next((s for s in self.sources if s.id == str(sid).strip().lower()), None)
        if src is None:
            return False
        src.on = bool(on)
        if self.state_path is not None:
            keep = {s.id: s.on for s in self.sources if s.on != s.default_on}
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_name(self.state_path.name + ".tmp")
            with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"on": keep}, indent=1, sort_keys=True) + "\n")
            os.replace(tmp, self.state_path)
        self._snap["at"] = 0.0  # stale now; the next snapshot() rebuilds (in the background on the server)
        if self.background and not self._lock.locked():
            threading.Thread(target=self._rebuild, daemon=True).start()
        return True

    def progress(self) -> dict:
        return dict(self._prog)

    def devops(self, src: Source) -> devops_src.Devops:
        key = str(src.root)
        if key not in self._devops:
            self._devops[key] = devops_src.Devops(src.root)
        return self._devops[key]

    def primary_devops(self) -> devops_src.Devops | None:
        for s in self.sources:
            if s.kind == "devops" and s.on:
                return self.devops(s)
        return None

    def _ns(self):
        d = self.primary_devops()
        if d is None:  # tokens and slugs still come from the lifted DEVOPS code
            d = self._devops.setdefault("<none>", devops_src.Devops(HERE / "_nodevops"))
        return d.ns

    def _never(self, path: str) -> bool:
        n = _nc(path)
        return any(n == x or n.startswith(x.rstrip("\\/") + os.sep) for x in self.never)

    # ---------------------------------------------------------------- parity mode
    def devops_search(self, q: str, limit: int = 20, unlocked: set[str] | None = None) -> dict:
        d = self.primary_devops()
        if d is None:
            return {"q": q, "terms": [], "items": [], "total": 0, "ms": 0.0}
        return d.search_run(q, limit, unlocked)

    # ---------------------------------------------------------------- facts
    def facts(self, path: str, mt: int, size: int, *, sky: bool = False, pkg: Path | None = None) -> dict:
        side = ()
        if pkg is not None:
            side = tuple(_mt(pkg / n) for n in ("meta.yaml", "cu-tags.yaml", "rosedoc.yaml", "skydoc.yaml"))
        key = (path, str(pkg or ""))
        got = self._facts.get(key)
        if got and got[0] == (mt, size, side):
            return got[1]
        ns = self._ns()
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        if path.lower().endswith(".chip"):
            meta, body = fs.read_chip(text, ns["parse_fm"])
        elif path.lower().endswith(".txt"):
            meta, body = ns["parse_fm"](text)
        else:
            meta, body = ns["parse_fm"](text)
        f = self._facts_from(meta, body, pkg)
        f["mtime"] = mt / 1e9
        f["ext"] = Path(path).suffix.lower()
        self._facts[key] = ((mt, size, side), f)
        return f

    def _facts_from(self, meta: dict, body: str, pkg: Path | None = None) -> dict:
        ns = self._ns()
        tag_slug, split_tags, TAG_RE = ns["tag_slug"], ns["split_tags"], ns["TAG_RE"]
        title = str(meta.get("title") or "")
        tags: list[str] = []
        for k, v in meta.items():
            if str(k).lower() in ("tags", "tag"):
                tags += [tag_slug(t) for t in split_tags(str(v))]
        for blob in (body, str(meta.get("line") or ""), title):
            tags += [tag_slug(m.group(1)) for m in TAG_RE.finditer(blob or "")]
        cites = list(ns["chip_codes_from_blob"]((body or "") + "\n" + title))
        for key in ("code", "chips", "chip", "chipcode", "kven", "cites", "edges"):
            for piece in ns["CHIP_SPLIT"].split(str(meta.get(key) or "")):
                c = ns["cb_norm"](piece) or ns["chip_code_norm"](piece)
                if c:
                    cites.append(c)
        own = ns["norm_crate"](str(meta.get("crate") or ""))
        refs = {ns["norm_crate"](m.group(1)) for m in CRATE_ANY_RE.finditer(body or "")}
        refs |= {ns["norm_crate"](m.group(1)) for m in ns["CITE_CRATE_RE"].finditer(body or "")}
        words = {m.group(1).lower() for m in ns["DICT_SIGIL_RE"].finditer(body or "")}
        words |= {m.group(1).strip().lower() for m in DEF_RE.finditer(body or "")}
        fields: dict[str, list[str]] = {}
        for k, v in meta.items():
            if str(k).lower() in ns["CODEWORD_KEYS"]:
                continue
            fields.setdefault(str(k).strip().lower(), []).append(str(v or "").strip().lower())
        pins: list[str] = []
        created = _when(meta.get("created") or meta.get("date") or meta.get("made"))
        if pkg is not None:
            rd = ns["_rd"]
            try:
                marker = rd.read_marker(pkg)
                own = own or ns["norm_crate"](str(marker.get("crate") or ""))
                if not title:
                    title = str(marker.get("title") or "")
                created = created or _when(marker.get("created"))
            except Exception:
                pass
            def yfile(name: str, fallback):
                try:
                    got = fs.load_yaml((pkg / name).read_text(encoding="utf-8-sig"))
                except OSError:
                    return {}
                if isinstance(got, dict):
                    return got
                try:
                    return fallback(pkg) or {}
                except Exception:
                    return {}
            try:
                for house, sec in (yfile(rd.META, rd.read_meta) or {}).items():
                    for fld in (sec or {}).get("fields") or [] if isinstance(sec, dict) else []:
                        if isinstance(fld, dict) and fld.get("label"):
                            fields.setdefault(str(fld["label"]).strip().lower(), []).append(
                                str(fld.get("value") or "").strip().lower())
                            for c in ns["chip_codes_from_blob"](str(fld.get("value") or "")):
                                cites.append(c)
                    if isinstance(sec, dict) and house == "tps" and not created:
                        for st in sec.get("stamps") or []:
                            if isinstance(st, dict) and str(st.get("title") or "") == "created":
                                created = _when(st.get("at"))
            except Exception:
                pass
            try:
                for t in yfile(rd.CU, rd.read_cu).get("thoughts") or []:
                    if isinstance(t, dict):
                        s = tag_slug(str(t.get("id") or t.get("leaf") or ""))
                        if s:
                            pins.append(s)
            except Exception:
                pass
        author = [v for k in ("author", "creator", "by", "owner", "auth") for v in fields.get(k, [])]
        return {
            "tags": sorted({t for t in tags if t}), "pins": sorted(set(pins)), "cites": list(dict.fromkeys(cites)),
            "crate": own, "crate_refs": sorted(r for r in refs if r and r != own), "words": sorted(words),
            "fields": fields, "author": author,
            "type": [v for k in ("type", "kind") for v in fields.get(k, [])],
            "created": created, "title": title, "hidden": ns["note_list_hidden"](meta),
        }

    # ---------------------------------------------------------------- rows
    def _plain_row(self, src_id: str, src_title: str, root: Path, path: Path, meta: dict, body: str,
                   title: str, kind: str, devops_host: bool, rel_page: str | None = None) -> dict:
        ns = self._ns()
        try:
            rel_file = path.relative_to(root).as_posix()
        except ValueError:
            rel_file = path.name
        rel = rel_page if rel_page is not None else rel_file
        folder = Path(rel_file).parent.as_posix()
        folder = "" if folder == "." else folder
        if path.suffix.lower() == ".sky" or path.name.lower() == "file.sky":
            body = fs.sky_plain(body)
        plain = ns["_search_plain"](body) if path.suffix.lower() != ".txt" else " ".join(body.split())
        if devops_host:
            address = ns["format_pocket"](src_id, rel).rstrip("/") if rel else ns["format_pocket"](src_id)
            href = "/?h=" + quote(src_id) + ("&p=" + quote(rel, safe="/") if rel else "")
        else:
            address = src_id + "/" + rel
            href = ""
        bits = [str(v).strip() for k, v in meta.items()
                if str(k).strip().lower() not in ns["CODEWORD_KEYS"] and str(k).strip().lower() != "crate"
                and str(v or "").strip()]
        return {
            "host": src_id, "host_title": src_title, "rel": rel, "folder": folder, "file_is_shell": False,
            "title": title, "title_low": ns["_search_low"](title), "address": address, "addr_low": address.lower(),
            "href": href, "crate": ns["norm_crate"](str(meta.get("crate") or "")),
            "meta_low": ns["_search_low"](" \u00b7 ".join(bits)), "body": plain, "body_low": ns["_search_low"](plain),
            "hidden": ns["note_list_hidden"](meta), "codeword": "", "where": "", "rd": "",
        }

    def _pkg_rows(self, src_id, src_title, root, pkg: Path, devops_host: bool, note_ids: set) -> tuple[list, dict]:
        ns = self._ns()
        page = fs.package_page(pkg)
        if page is None:
            return [], {}
        st = page.stat()
        f = self.facts(str(page), st.st_mtime_ns, st.st_size, pkg=pkg)
        text = page.read_text(encoding="utf-8", errors="replace")
        meta, body = ns["parse_fm"](text)
        title = f["title"] or str(meta.get("title") or "").strip() or pkg.name.rsplit(".", 1)[0]
        rel_pkg = pkg.relative_to(root).as_posix()
        base = self._plain_row(src_id, src_title, root, page, meta, body, title, "", devops_host, rel_pkg)
        base["folder"] = pkg.parent.relative_to(root).as_posix() if pkg.parent != root else ""
        base["crate"] = f["crate"]
        base["rd"] = str(pkg)
        rows = [base]
        try:
            extra = ns["_rd_search_rows"](base)
        except Exception:
            extra = []
        seen = {r.get("note_id") for r in extra if r.get("note_id")}
        cdir = pkg / "notes"
        if cdir.is_dir():  # carbon note chips (TFC)
            for c in sorted(cdir.glob("*.chip")):
                try:
                    cm, cb = fs.read_chip(c.read_text(encoding="utf-8", errors="replace"), ns["parse_fm"])
                except OSError:
                    continue
                nid = str(cm.get("id") or c.stem)
                note_ids.add(nid)
                if nid in seen:
                    continue
                seen.add(nid)
                t = str(cm.get("title") or "").strip()
                r = dict(base)
                plain = " ".join(" \u00b7 ".join(b for b in (t, str(cm.get("classification") or ""), cb) if b).split())
                r.update({"where": "note: " + (t or nid), "body": plain, "body_low": ns["_search_low"](plain),
                          "meta_low": "", "rd": "", "note_id": nid, "note_title": t or nid})
                rows.append(r)
        rows += extra
        kind = "skydoc" if pkg.name.lower().endswith(".skydoc") else "rosedoc"
        return rows, dict(f, kind=kind, path=str(page))

    def _folder_rows(self, src: Source, claimed: set, note_ids: set, *, devops_host: tuple | None = None) -> list:
        """(row, x) for a folder source (or the extra .sky/.txt/.chip/skydoc pass over a DEVOPS host)."""
        ns = self._ns()
        root = src.root
        out = []
        locks: dict = {}
        sid, stitle = (devops_host if devops_host else (src.id, src.title))
        for item in fs.walk(root):
            if not devops_host and len(out) % 200 == 0:
                self._prog["rows"] = len(out)
            if item[0] == "pkg":
                pkg = item[1]
                key = _nc(pkg)
                if key in claimed or self._never(str(pkg)):
                    continue
                if fs.codeword_locked(pkg.parent, root, ns["meta_codeword"], ns["parse_fm"], locks):
                    continue
                claimed.add(key)
                ck = ("pkg", key, sid, stitle, bool(devops_host), str(root))
                sig = _pkg_sig(pkg)
                hit = self._rows.get(ck)
                if hit and hit[0] == sig:
                    rows, x, nids = hit[1]
                    note_ids.update(nids)
                else:
                    nids: set = set()
                    try:
                        rows, x = self._pkg_rows(sid, stitle, root, pkg, bool(devops_host), nids)
                    except OSError:
                        continue
                    note_ids.update(nids)
                    self._rows[ck] = (sig, (rows, x, nids))
                for i, r in enumerate(rows):
                    xr = dict(x, src=src.id, kind=(x["kind"] if i == 0 or not r.get("note_id") else "note"))
                    out.append((r, xr))
                continue
            _, path, mt, size = item
            key = _nc(path)
            if key in claimed or self._never(str(path)):
                continue
            low = path.name.lower()
            if low in ("file.md", "file.sky") and fs.is_package(path.parent):
                continue
            if fs.codeword_locked(path.parent, root, ns["meta_codeword"], ns["parse_fm"], locks):
                continue
            claimed.add(key)
            ck = ("file", key, sid, stitle, bool(devops_host), str(root))
            hit = self._rows.get(ck)
            if hit and hit[0] == (mt, size):
                row, x, kind, nid = hit[1]
                if kind == "note" and nid and nid in note_ids:
                    continue
                out.append((row, x))
                continue
            f = self.facts(str(path), mt, size)
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            ext = path.suffix.lower()
            nid = ""
            if ext == ".chip":
                meta, body = fs.read_chip(text, ns["parse_fm"])
                kind = "note" if str(meta.get("chip") or "").startswith("cc.tfc.note") else "chip"
                nid = str(meta.get("id") or "")
                title = str(meta.get("title") or meta.get("name") or "").strip() or path.stem
            elif ext == ".txt":
                meta, body = ns["parse_fm"](text)  # a .txt with front matter reads it like .md does
                kind = "txt"
                if meta:
                    title = str(meta.get("title") or "").strip() or path.stem
                else:
                    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
                    title = first.lstrip("#").strip()[:120] or path.stem
            else:
                meta, body = ns["parse_fm"](text)
                kind = "page"
                title = str(meta.get("title") or "").strip() or path.stem
            rel_page = None
            if devops_host and ext in (".sky", ".md"):
                rp = path.relative_to(root).as_posix()
                rel_page = rp[: -len(ext)]
            row = self._plain_row(sid, stitle, root, path, meta, body, title, kind, bool(devops_host), rel_page)
            bin_ = next((p for p in path.parents if p.name.lower().endswith(".rosebin")), None)
            x = dict(f, kind=kind, src=src.id, path=str(path))
            if bin_ is not None:
                x["bin"] = bin_.name.rsplit("-", 1)[0]
                row["host_title"] = stitle + " \u00b7 " + x["bin"]
            self._rows[ck] = ((mt, size), (row, x, kind, nid))
            if kind == "note" and nid and nid in note_ids:
                continue  # its doc already shows it (carbon copy)
            out.append((row, x))
        return out

    def _code_rows(self, d: devops_src.Devops, claimed: set) -> list:
        """Every codebay box (hand banks and glass banks) plus one row per registered bank."""
        ns = d.ns
        out = []
        try:
            host = ns["codes_host"]()
        except Exception:
            host = None
        if host is None or not host.root.is_dir():
            return out
        root = host.root.resolve()
        with ns["using_host"](host):
            reg = ns["cb_registry"]() or {}
            for p in sorted(root.rglob("*.md")):
                if any(part[:1] in ".~" for part in p.relative_to(root).parts):
                    continue
                key = _nc(p)
                if key in claimed:
                    continue
                claimed.add(key)
                row = ns["_search_read_row"](host, root, str(p))
                if row is None:
                    continue
                meta = ns["parse_fm"](p.read_text(encoding="utf-8", errors="replace"))[0]
                code = ns["cb_page_code"](p.relative_to(root).as_posix(), meta)
                if not code:
                    continue
                row = dict(row)
                ttl = row["title"]
                row["title"] = code if ttl.lower() in (code.lower(), "", p.parent.name.lower()) else code + " \u00b7 " + ttl
                row["title_low"] = ns["_search_low"](row["title"])
                st = p.stat()
                f = self.facts(str(p), st.st_mtime_ns, st.st_size)
                out.append((row, dict(f, kind="code", src="codebay", path=str(p), code=code,
                                      bank=code.split("-", 1)[0], glass=bool(ns["cb_is_glass"](code.split("-", 1)[0])))))
        for bank, meta in sorted(reg.items()):
            meta = meta if isinstance(meta, dict) else {}
            bits = " \u00b7 ".join(f"{k}: {v}" for k, v in meta.items() if v not in (None, ""))
            title = f"{bank} bank" + (" \u00b7 " + str(meta.get("meaning")) if meta.get("meaning") else "")
            row = {"host": host.name, "host_title": host.title or host.name, "rel": bank, "folder": "",
                   "file_is_shell": False, "title": title, "title_low": ns["_search_low"](title),
                   "address": ns["format_pocket"](host.name, bank), "addr_low": ns["format_pocket"](host.name, bank).lower(),
                   "href": "/?h=" + quote(host.name) + "&p=" + quote(bank), "crate": "", "meta_low": "",
                   "body": bits, "body_low": ns["_search_low"](bits), "hidden": False, "codeword": "", "where": "", "rd": ""}
            out.append((row, {"kind": "bank", "src": "codebay", "code": bank, "bank": bank, "tags": [], "pins": [],
                              "cites": [bank], "crate": "", "crate_refs": [], "words": [], "fields": {k: [str(v).lower()] for k, v in meta.items()},
                              "author": [], "type": [], "created": None, "mtime": 0.0, "ext": ".yaml",
                              "path": str(root / "_banks.yaml"), "glass": str(meta.get("source") or "") == "glass"}))
        return out

    def snapshot(self, wait: bool = False) -> dict:
        """The index. Older than REFRESH_SEC: rebuild. With an index already in hand, a server
        (background=True) answers from it while one rebuild runs behind; tests and parity wait."""
        snap = self._snap
        if time.monotonic() - snap["at"] < REFRESH_SEC and snap["rows"]:
            return snap
        if self.background and snap["rows"] and not wait:
            if not self._lock.locked():
                threading.Thread(target=self._rebuild, daemon=True).start()
            return snap
        return self._rebuild()

    def _rebuild(self) -> dict:
        with self._lock:
            if time.monotonic() - self._snap["at"] < REFRESH_SEC and self._snap["rows"]:
                return self._snap
            self._prog.update(building=True, src="", rows=0)
            try:
                self._snap = self._build()
            finally:
                self._prog.update(building=False, src="", rows=0)
            return self._snap

    def _build(self) -> dict:
        rows: list = []
        claimed: set = set()
        note_ids: set = set()
        status = []
        for src in self.sources:
            t0 = time.perf_counter()
            n0 = len(rows)
            if src.on:
                self._prog.update(src=src.id, rows=0)
            if not src.on:
                status.append({"id": src.id, "on": False, "root": str(src.root), "title": src.title, "note": src.note})
                continue
            if not src.root.is_dir():
                # not there right now (moved, unplugged drive): keep the choice, show 0, pick it up when it returns
                status.append({"id": src.id, "on": True, "root": str(src.root), "title": src.title, "error": "missing",
                               "rows": 0})
                continue
            if src.kind == "devops":
                d = self.devops(src)
                ns = d.ns
                memo: dict = {}
                twins: dict = {}
                skylocks: dict = {}
                hroots = {h.name: h.root.resolve() for h in ns["_search_hosts"]()}
                for path_s, mt, size, frows in d.file_rows():
                    claimed.add(_nc(path_s))
                    main = frows[0]
                    if not self.devops_only and main["host"] in hroots and fs.codeword_locked(
                            Path(path_s).parent, hroots[main["host"]], ns["meta_codeword"], ns["parse_fm"], skylocks):
                        continue  # FIND also honors a _shell.sky codeword (DEVOPS search reads _shell.md only)
                    if main.get("rd"):
                        claimed.add(_nc(main["rd"]))
                        f = self.facts(path_s, mt, size, pkg=Path(main["rd"]))
                        kind = "rosedoc"
                    else:
                        f = self.facts(path_s, mt, size)
                        kind = "page"
                    for i, r in enumerate(frows):
                        rk = kind if (i == 0 or not r.get("note_id")) else "note"
                        x = dict(f, kind=rk, src=src.id, path=path_s, devops=True)
                        if rk == "note":
                            x = dict(x, tags=sorted({ns["tag_slug"](m.group(1)) for m in ns["TAG_RE"].finditer(r["body"])} - {""}),
                                     cites=list(ns["chip_codes_from_blob"](r["body"])))
                        rows.append((r, x))
                        if i == 0 and path_s.lower().endswith(".md"):
                            twins[_nc(path_s[:-3] + ".sky")] = len(rows) - 1
                if self.devops_only:
                    status.append({"id": src.id, "on": True, "root": str(src.root), "title": src.title,
                                   "rows": len(rows) - n0})
                    continue
                # extra pass: .sky / .txt / .chip / .skydoc and sky-only rosedocs in the same go hosts
                for host in ns["_search_hosts"]():
                    hroot = host.root.resolve()
                    sub = Source(src.id, "folder", str(hroot), host.title or host.name)
                    for r, x in self._folder_rows(sub, claimed, note_ids, devops_host=(host.name, host.title or host.name)):
                        if d.locked(r, set(), memo):
                            continue
                        x["devops"] = True
                        tw = twins.get(_nc(x.get("path", "")))
                        if tw is not None and x.get("kind") == "page":
                            rows[tw] = (r, x)  # x.sky beside x.md: DEVOPS shows the .sky
                        else:
                            rows.append((r, x))
                if d.codes_root() is not None:
                    rows.extend(self._code_rows(d, claimed))
            else:
                if self._never(str(src.root)):
                    continue
                rows.extend(self._folder_rows(src, claimed, note_ids))
            status.append({"id": src.id, "on": True, "root": str(src.root), "title": src.title, "rows": len(rows) - n0,
                           "ms": round((time.perf_counter() - t0) * 1000, 1)})
        # notes whose doc arrived later than the master chip
        rows = [(r, x) for r, x in rows if not (x.get("kind") == "note" and not r.get("note_id")
                                                 and str(x.get("path", "")).lower().endswith(".chip")
                                                 and Path(x["path"]).stem.rsplit("-", 1)[-1] in note_ids)]
        views = {}
        for r, x in rows:
            k = vkey(x.get("path") or r["address"])
            x["view"] = "/view?k=" + k
            views.setdefault(k, x.get("path"))
        return {"at": time.monotonic(), "rows": rows, "views": views, "status": status}

    # ---------------------------------------------------------------- search
    def search(self, q: str, params: dict | None = None, limit: int = 20, unlocked: set[str] | None = None) -> dict:
        t0 = time.perf_counter()
        params = params or {}
        spec = fq.parse(q, params)
        if spec.get("plain"):
            res = self.devops_search(q, limit, unlocked)
            res["mode"] = "plain"
            return res
        snap = self.snapshot()
        ns = self._ns()
        terms = [fold(t) for t in ns["_search_terms"](spec.get("text", ""))]
        not_terms = [fold(t) for t in spec["not_terms"]]
        limit = max(1, min(200, int(limit or 20)))
        if not terms and not spec["advanced"]:
            return {"q": q, "terms": [], "items": [], "total": 0, "ms": 0.0, "mode": "merged"}
        memo: dict = {}
        unlocked = unlocked or set()
        devmap = {s.id: self.devops(s) for s in self.sources if s.kind == "devops" and s.on}
        whole = " ".join(terms)
        off = self.off_ids()
        scored = []
        for row, x in snap["rows"]:
            if row["hidden"]:
                continue
            if off and x.get("src") in off:
                continue  # just switched off: gone at once, before the re-index lands
            if not self._pass(spec, row, x):
                continue
            tl, al, ml, bl = _folded(row)  # FND-H: accents dropped, same length as the shown text
            if any(t in tl or t in al or t in ml or t in bl for t in not_terms):
                continue
            worst, hits, missed = 0, 0, 0
            if terms:
                for t in terms:
                    if t in tl:
                        tier = 2
                    elif t in ml:
                        tier = 3
                    elif t in bl:
                        tier = 4
                    elif t in al:
                        tier = 5  # FND-E: only the folder / path / address has the word: below title, details, body
                    else:
                        missed += 1
                        continue
                    worst = max(worst, tier)
                    hits += bl.count(t) if len(t) > 1 else 0
                if missed and (spec["match"] == "all" or missed == len(terms)):
                    continue
                if tl == whole:
                    worst = 0
                elif tl.startswith(whole):
                    worst = 1
            else:
                worst = 6
            if x.get("devops") and x.get("kind") not in ("code", "bank"):
                d = devmap.get(str(x.get("src") or ""))
                if d is not None and d.locked(row, unlocked, memo):
                    continue
            if spec["sort"] == "title":
                key = (tl, al)
            elif spec["sort"] in ("modified", "oldest"):
                mt = float(x.get("mtime") or 0)
                key = ((-mt if spec["sort"] == "modified" else mt), tl, al)
            else:
                key = (missed, worst, -min(hits, 999), len(tl), al)
            scored.append((key, worst, row, x))
        scored.sort(key=lambda s: s[0])
        res = group(ns, [(w, r, x) for _k, w, r, x in scored], terms, limit)
        res.update({"q": q, "terms": terms, "ms": round((time.perf_counter() - t0) * 1000.0, 1), "mode": "merged",
                    "spec": {k: v for k, v in spec.items() if v and k not in ("advanced",)}})
        return res

    def _pass(self, spec: dict, row: dict, x: dict) -> bool:
        ns = self._ns()
        if spec["in"] or spec["not_in"]:
            names = {str(x.get("src") or "").lower(), str(row.get("host") or "").lower(), str(x.get("bin") or "").lower()}
            if spec["in"] and not (names & set(spec["in"])):
                return False
            if names & set(spec["not_in"]):
                return False
        kind = x.get("kind") or "page"
        if spec["is"] and kind not in spec["is"]:
            return False
        if kind in spec["not_is"]:
            return False
        if spec["ext"] and (x.get("ext") or "") not in spec["ext"]:
            return False
        if spec["tags"] or spec["not_tags"]:
            have = set(x.get("tags") or []) | set(x.get("pins") or [])
            for t in spec["tags"]:
                if ns["tag_slug"](t) not in have:
                    return False
            for t in spec["not_tags"]:
                if ns["tag_slug"](t) in have:
                    return False
        if spec["cites"] or spec["not_cites"]:
            mine = list(x.get("cites") or [])
            if x.get("code"):
                mine.append(x["code"])

            def under(needle: str) -> bool:
                n = self._norm.get(needle)
                if n is None:
                    n = self._norm[needle] = ns["cb_norm"](needle) or ns["chip_code_norm"](needle) or needle
                if re.fullmatch(r"[A-Za-z]{1,12}", n):  # a bare bank: every code in it
                    return any(c and c.split("-", 1)[0].upper() == n.upper() for c in mine)
                return any(c and ns["cb_cite_under"](c, n) for c in mine)
            for c in spec["cites"]:
                if not under(c):
                    return False
            for c in spec["not_cites"]:
                if under(c):
                    return False
        for w in spec["words"]:
            if w not in (x.get("words") or []):
                return False
        for c in spec["crates"]:
            n = ns["norm_crate"](c)
            if not n:
                return False
            if n != (x.get("crate") or row.get("crate")) and n not in (x.get("crate_refs") or []):
                return False
        for label, value, neg in spec["fields"]:
            if label in ("author", "creator"):
                vals = list(x.get("author") or [])
            elif label in ("type", "kind"):
                vals = list(x.get("type") or [])
            else:
                vals = (x.get("fields") or {}).get(label)
                vals = list(vals) if vals is not None else None
            rng = fq.field_range(value) if value else None
            if rng:
                hit = bool(vals) and any(_in_range(v, rng) for v in vals)
            else:
                hit = bool(vals) if not value else bool(vals) and any(value in v for v in vals)
            if hit == neg:
                return False
        for key, xkey in (("modified", "mtime"), ("created", "created")):
            rng = spec.get(key)
            if rng:
                v = x.get(xkey)
                if not v:
                    return False
                lo, hi = rng
                if (lo is not None and v < lo) or (hi is not None and v >= hi):
                    return False
        return True

    # ---------------------------------------------------------------- view + threads
    def vocab(self) -> "fv.Vocab":
        """What the current index actually uses (field names, values, tags, ...); rebuilt with the index."""
        snap = self.snapshot()
        got = snap.get("vocab")
        if got is None:
            got = snap["vocab"] = fv.Vocab.build(snap["rows"], self._ns()["CODEWORD_KEYS"])
        return got

    def view(self, key: str) -> dict | None:
        snap = self.snapshot()
        path = snap["views"].get(key)
        if not path or fs.is_clasped_path(path):
            return None
        rows = [(r, x) for r, x in snap["rows"] if x.get("view") == "/view?k=" + key]
        if not rows:
            return None
        row, x = rows[0]
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        notes = [{"title": r.get("note_title") or "", "body": r["body"]} for r, xx in rows if r.get("note_id")]
        return {"row": row, "x": x, "text": text, "notes": notes, "threads": self.threads(row, x)}

    def threads(self, row: dict, x: dict, per: int = 12) -> list[dict]:
        """Cross-thread view: everything else that shares this page's crate, tags, cites or words."""
        snap = self.snapshot()
        ns = self._ns()
        me = x.get("path")
        off = self.off_ids()
        out = []

        def hits(pred) -> list[dict]:
            got, seen = [], set()
            for r, xx in snap["rows"]:
                if xx.get("path") == me or r["hidden"] or xx.get("src") in off:
                    continue
                if xx.get("view") in seen:
                    continue
                if pred(r, xx):
                    seen.add(xx.get("view"))
                    got.append({"title": r["title"] if not r.get("note_id") else r["title"] + " \u00b7 " + (r.get("note_title") or ""),
                                "address": r["address"], "view": xx.get("view"),
                                "kind": xx.get("kind"), "src": xx.get("src")})
            return got

        crate = x.get("crate") or row.get("crate")
        if crate:
            out.append({"label": "cites this crate", "token": "crate:" + crate,
                        "hits": hits(lambda r, xx: crate in (xx.get("crate_refs") or []))})
        code = x.get("code")
        if code:
            out.append({"label": "cites " + code, "token": "^" + code,
                        "hits": hits(lambda r, xx: any(ns["cb_cite_under"](c, code) for c in xx.get("cites") or []))})
        for c in (x.get("cites") or [])[:8]:
            out.append({"label": "^" + c, "token": "^" + c,
                        "hits": hits(lambda r, xx, c=c: c in (xx.get("cites") or []) or xx.get("code") == c)})
        for t in (list(x.get("tags") or []) + list(x.get("pins") or []))[:10]:
            out.append({"label": "#" + t, "token": "#" + t,
                        "hits": hits(lambda r, xx, t=t: t in (xx.get("tags") or []) or t in (xx.get("pins") or []))})
        for w in (x.get("words") or [])[:6]:
            out.append({"label": "$" + w, "token": "$" + w, "hits": hits(lambda r, xx, w=w: w in (xx.get("words") or []))})
        stem = Path(str(me or "")).stem
        if stem and stem not in ("file", "index", "_shell"):
            low = stem.lower()
            out.append({"label": "also this name", "token": '"' + stem + '"',
                        "hits": hits(lambda r, xx: Path(str(xx.get("path") or "")).stem.lower() == low)})
        for t in out:
            t["n"] = len(t["hits"])
            t["hits"] = t["hits"][:per]
        return [t for t in out if t["n"]]

    def off_ids(self) -> set:
        off = {s.id for s in self.sources if not s.on}
        if any(s.kind == "devops" and not s.on for s in self.sources):
            off.add("codebay")
        return off

    def status(self) -> list[dict]:
        return self.snapshot().get("status") or []


def group(ns, scored: list, terms: list[str], limit: int) -> dict:
    """search_run's grouping, item for item (ROSEDOC_SEARCH_SUBS): one result per href (or per view for
    rows with no DEVOPS href); rosedoc notes ride under it, other part hits become "also in"."""
    groups: dict[str, dict] = {}
    order: list[str] = []
    for worst, row, x in scored:
        gk = row["href"] or x.get("view") or row["address"]
        g = groups.get(gk)
        if g is None:
            g = groups[gk] = {"main": None, "worst": worst, "notes": [], "also": [], "x": x}
            order.append(gk)
        if row.get("note_id"):
            g["notes"].append(row)
        elif g["main"] is None:
            g["main"] = row
            g["x"] = x
        elif row.get("where") and row["where"] not in g["also"]:
            g["also"].append(row["where"])
    items: list[dict] = []
    for gk in order[:limit]:
        g = groups[gk]
        row = g["main"]
        only_notes = row is None
        if only_notes:
            row = g["notes"][0]
        base = row["href"] or g["x"].get("view") or ""
        subs = []
        for nr in g["notes"][:25]:
            s_snip, s_marks = ns["_search_snippet"](_folded_row(nr), terms, 120)
            subs.append({
                "title": nr.get("note_title") or "",
                "title_marks": ns["_search_marks"](fold(nr.get("note_title") or ""), terms),
                "note_id": nr["note_id"],
                "href": base + "&note=" + quote(nr["note_id"]) + "#" + quote(nr["note_id"]),
                "snippet": s_snip,
                "marks": s_marks,
            })
        if only_notes:
            snip, marks = "", []
        else:
            snip, marks = ns["_search_snippet"](_folded_row(row), terms)
        x = g["x"]
        items.append({
            "title": row["title"],
            "title_marks": ns["_search_marks"](fold(row["title_low"]), terms),
            "address": row["address"],
            "href": row["href"],
            "host": row["host"],
            "host_title": row["host_title"],
            "crate": row["crate"],
            "snippet": snip,
            "marks": marks,
            "tier": g["worst"],
            "where": "" if only_notes else (row.get("where") or ""),
            "subs": subs,
            "also": g["also"],
            # FIND extras (not in DEVOPS's answer)
            "src": x.get("src"), "kind": x.get("kind"), "view": x.get("view"), "ext": x.get("ext"),
            "modified": x.get("mtime"), "tags": (x.get("tags") or [])[:12], "devops": bool(x.get("devops")),
        })
    return {"items": items, "total": len(order)}
