#!/usr/bin/env python3
"""FIND (cc.fnd): one search across DEVOPS, every codebay bank and the cabinet bins.

Read-only. Serves the FIND page and a small JSON API over the shared find lib
(.mypi/libs/find inside a Surface, or the bundled vendor/find copy standalone). Nothing here writes under any source.

  GET /                 the FIND page (search box, advanced panel, preview)
  GET /api/search       q + advanced params -> grouped results (same shape as DEVOPS gofind, plus src/kind/view)
  GET /api/view?k=KEY   one result: text, facts, cab notes, cross-threads
  GET /api/asset?k=KEY&p=REL  an image a page links (REL from that page's folder), only inside a source that is on
  GET /api/sources      each source: state on / off / missing / indexing, rows and build time
  POST /api/sources/toggle {"id", "on"} (header X-FIND: 1)  her on/off choice, kept in data/sources_state.json
  GET /api/vocab        what the index actually uses: field names (count, inferred type), top tags, crates, cites ...
  GET /api/vocab/values ?field=<label>&q=  that field's used values  |  ?facet=field|tag|crate|cite|author|...&q=
  GET /api/health       {ok, sku, port}
  GET /skins/...        the theme loader and skins, read-only (ROM_DECK/skins/dsc_serve.py, like MED)

LAN: FND_HOST=0.0.0.0 plus FIND_LAN_FILE=<*.local with SURFACE_LAN_PASS=...>.
This PC (loopback) is always let in; anyone else passes the passphrase gate
(cookie fnd_lan). Refuses to bind off loopback without a passphrase.
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.dont_write_bytecode = True  # keep the lib and rom folders free of __pycache__

HERE = Path(__file__).resolve().parent
ROM = HERE / "rom"
SKU = "cc.fnd"
HOST = os.environ.get("FND_HOST", "127.0.0.1")
PORT = int(os.environ.get("FND_PORT", "43188"))
DEVOPS_PORT = int(os.environ.get("FND_DEVOPS_PORT", "43230"))
VENDOR = HERE / "vendor"  # bundled copies for a standalone checkout


def _find_lib(start: Path) -> Path:
    """Search engine library, in order: FIND_LIB (only when find_engine.py exists there),
    the nearest parent .mypi/libs/find (inside a Surface), then the bundled vendor/find copy."""
    env = os.environ.get("FIND_LIB", "").strip()
    if env:
        cand = Path(os.path.expandvars(os.path.expanduser(env)))
        if (cand / "find_engine.py").is_file():
            return cand
    for p in [start, *start.resolve().parents]:
        cand = p / ".mypi" / "libs" / "find"
        if (cand / "find_engine.py").is_file():
            return cand
    return VENDOR / "find"


LIB = _find_lib(HERE)
sys.path.insert(0, str(LIB))
import find_engine  # noqa: E402
import query as fq  # noqa: E402

for _vp in (VENDOR / "cabs" / "vendor",):
    if _vp.is_dir() and str(_vp) not in sys.path:
        sys.path.append(str(_vp))
sys.path.insert(0, str(HERE))
import lan_gate  # noqa: E402  (FIND's own copy; cookie fnd_lan)


def _skins_dir(start: Path) -> Path:
    """Theme loader folder: DECK_BUILTIN_SKINS, parent .mypi/skins or skins/ (flat
    Cartridge Surface), Maker_CC/ROM_DECK/skins, or bundled vendor/skins."""
    env = os.environ.get("DECK_BUILTIN_SKINS", "").strip()
    if env:
        cand = Path(os.path.expandvars(os.path.expanduser(env)))
        if (cand / "dsc_serve.py").is_file():
            return cand
    for p in [start, *start.resolve().parents]:
        for rel in (
            (".mypi", "skins"),
            ("skins",),
            ("_hostdata", "skins"),
            ("Maker_CC", "ROM_DECK", "skins"),
        ):
            cand = p.joinpath(*rel)
            if (cand / "dsc_serve.py").is_file():
                return cand
    bundled = start / "vendor" / "skins"
    if (bundled / "dsc_serve.py").is_file():
        return bundled
    return Path()


# theme loader on FIND's own origin, so the LAN copy is skinned too (was http://127.0.0.1:43170/skins/dsc-load.js)
_SK = _skins_dir(HERE)
if _SK.is_dir() and str(_SK) not in sys.path:
    sys.path.insert(0, str(_SK))
try:
    import dsc_serve as _dsc_serve  # noqa: E402
except ImportError:
    _dsc_serve = None

LAN_FILE = os.environ.get("FIND_LAN_FILE", "")
LAN_PASS = ""
if LAN_FILE:
    try:
        for _ln in Path(LAN_FILE).read_text(encoding="utf-8-sig").splitlines():
            _k, _, _v = _ln.strip().partition("=")
            if _k.strip() in ("FIND_LAN_PASS", "SURFACE_LAN_PASS") and _v.strip() and not LAN_PASS:
                LAN_PASS = _v.strip()
    except OSError:
        LAN_PASS = ""

SOURCES_LOCKED = "Sources are set on the desk copy of FIND; this copy only searches them."
PARAM_KEYS = ("match", "sort", "in", "xin", "is", "xis", "tag", "xtag", "cite", "word", "crate", "field", "xfield",
              "exclude", "author", "creator", "type", "kind", "ext", "mod_from", "mod_to", "made_from", "made_to", "plain")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}

STATE_FILE = Path(os.environ.get("FIND_STATE_FILE") or (HERE / "data" / "sources_state.json"))
_ENGINE: find_engine.Engine | None = None
_ELOCK = threading.Lock()
_REG_SIG: tuple[str, int, int] | None = None


def _legacy_host() -> bool:
    # True on a released host that predates the shared folder registry.
    if os.environ.get("FIND_SOURCES", "").strip() or os.environ.get("ROSEWOOD_FOLDERS_FILE", "").strip():
        return False
    env_root = os.environ.get("MYPI_ROOT", "").strip()
    if not env_root:
        return False
    cfg = Path(os.path.expandvars(os.path.expanduser(env_root))).resolve() / "mypi.yaml"
    if not cfg.is_file():
        return False
    try:
        for line in cfg.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            s = line.split("#", 1)[0].strip()
            if s.startswith("connectors:") and s.split(":", 1)[1].strip().strip(chr(39) + chr(34)):
                return False
    except OSError:
        return False
    return True


def _legacy_added_file() -> Path:
    return STATE_FILE.with_name("added_sources.json")


def _read_legacy_added() -> list[dict]:
    p = _legacy_added_file()
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    rows = data.get("connectors") if isinstance(data, dict) else None
    return [r for r in rows if isinstance(r, dict) and r.get("id") and r.get("path")] if isinstance(rows, list) else []


def _registry_path() -> Path | None:
    """Shared .mypi/connectors.yaml path when FIND_SOURCES is not explicitly overridden."""
    if os.environ.get("FIND_SOURCES", "").strip():
        return None
    env_file = os.environ.get("ROSEWOOD_FOLDERS_FILE", "").strip()
    if env_file:
        return Path(os.path.expandvars(os.path.expanduser(env_file))).resolve()
    if _legacy_host():
        return None
    env_root = os.environ.get("MYPI_ROOT", "").strip()
    if env_root:
        return (Path(os.path.expandvars(os.path.expanduser(env_root))).resolve() / "connectors.yaml")
    for p in (HERE, *HERE.resolve().parents):
        cfg = p / "mypi.yaml"
        if cfg.is_file():
            for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
                s = line.split("#", 1)[0].strip()
                if s.startswith("connectors:"):
                    raw = s.split(":", 1)[1].strip().strip("'\"")
                    if raw:
                        cp = Path(os.path.expandvars(os.path.expanduser(raw)))
                        return (cp if cp.is_absolute() else (cfg.parent / cp)).resolve()
    return None


def _file_sig(p: Path | None) -> tuple[str, int, int] | None:
    if p is None or not p.is_file():
        return None
    try:
        st = p.stat()
        return (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _real_key(raw: str | Path) -> str:
    s = os.path.expandvars(os.path.expanduser(str(raw or "").strip()))
    if not s:
        return ""
    try:
        return os.path.normcase(os.path.realpath(s))
    except OSError:
        return os.path.normcase(os.path.abspath(s))



_REMOVED_ROM = "rom:"
_LEGACY_ROM_FOLDERS = {"decks": "datbox"}


def _rom_owner(raw: str | Path) -> str:
    """ROM key when a folder is one of a ROM's own data folders (.mypi/<ROM>, .mypi/decks, app-data/<ROM>)."""
    s = str(raw or "")
    if s.strip().lower().startswith(_REMOVED_ROM):
        return ""
    p = Path(_real_key(s))
    parent = p.parent.name.casefold()
    base = p.name.casefold()
    if parent == ".mypi":
        if base in ("users", "libs", "skins", "skin-packs", "connector-icons", "cache", "tmp"):
            return ""
        return _LEGACY_ROM_FOLDERS.get(base, base)
    if parent == "app-data":
        return base
    return ""


def _folder_has_files(path: str | Path) -> bool:
    try:
        q = Path(path)
        return q.is_dir() and any(q.iterdir())
    except OSError:
        return False


def _add_folder_to_registry(folder: str, name: str = "") -> tuple[int, dict]:
    if find_engine.fs.is_clasped_path(folder):
        return 400, {"ok": False, "error": "locked diary folders cannot be added"}
    try:
        root = Path(os.path.expandvars(os.path.expanduser(folder or ""))).resolve()
    except OSError:
        return 400, {"ok": False, "error": "that folder is not on this machine"}
    if not root.is_dir():
        return 400, {"ok": False, "error": "that folder is not on this machine"}
    if find_engine.fs.is_clasped_path(root):
        return 400, {"ok": False, "error": "locked diary folders cannot be added"}
    reg = _registry_path()
    legacy = _legacy_host()
    if legacy:
        return _add_legacy_folder(root, name)
    if reg is None:
        return 400, {"ok": False, "error": "no shared folder registry configured"}
    label = " ".join((name or root.name or "Folder").split())[:48]
    rk = _real_key(root)
    with _ELOCK:
        reg.parent.mkdir(parents=True, exist_ok=True)
        doc = find_engine.fs.load_yaml(reg.read_text(encoding="utf-8-sig")) if reg.is_file() else {}
        if not isinstance(doc, dict):
            doc = {}
        doc.setdefault("schema", "cc.tfc.connectors.v1")
        doc.setdefault("sku", "cc.tfc")
        rows = [r for r in (doc.get("connectors") or []) if isinstance(r, dict) and r.get("id") and r.get("path")]
        for existing in rows:
            if _real_key(str(existing.get("path") or "")) == rk:
                return 200, {"ok": True, "added": existing, "duplicate": True}
        rem_all = [str(x) for x in (doc.get("removed") or []) if x]
        owner = _rom_owner(root)
        # Adding back a removed ROM by picking an empty sibling folder (.mypi/datBOX while the
        # cards are in .mypi/decks): connect the folder that holds the files.
        if owner and not _folder_has_files(root):
            removed_with_files = [
                x for x in rem_all
                if not x.lower().startswith(_REMOVED_ROM) and _rom_owner(x) == owner
                and _real_key(x) != rk and _folder_has_files(x)
            ]
            if len(removed_with_files) == 1:
                root = Path(removed_with_files[0])
                rk = _real_key(root)
                for existing in rows:
                    if _real_key(str(existing.get("path") or "")) == rk:
                        return 200, {"ok": True, "added": existing, "duplicate": True}
        import secrets as _secrets
        row = {"id": _secrets.token_hex(4), "name": label, "path": str(root), "icon": ""}
        if owner:
            row["rom"] = "datBOX" if owner == "datbox" else root.name
        rows.append(row)
        rem = [x for x in rem_all if x.lower().startswith(_REMOVED_ROM) or _real_key(x) != rk]
        if owner:
            rem = [
                x for x in rem
                if not (x.lower().startswith(_REMOVED_ROM) and x[4:].strip().casefold() == owner)
                and (x.lower().startswith(_REMOVED_ROM) or _rom_owner(x) != owner)
            ]
        if rem:
            doc["removed"] = rem
        else:
            doc.pop("removed", None)
        doc["connectors"] = rows
        import yaml as _yaml
        text = _yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, default_flow_style=False, width=4096)
        tmp = reg.with_name(reg.name + ".tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        tmp.replace(reg)
        global _ENGINE, _REG_SIG
        _ENGINE = None
        _REG_SIG = None
    return 200, {"ok": True, "added": row}


def _add_legacy_folder(root: Path, name: str = "") -> tuple[int, dict]:
    # Older host: keep added folders beside FIND's own state and leave its original sources alone.
    global _ENGINE, _REG_SIG
    current = engine()
    rk = _real_key(root)
    with _ELOCK:
        p = _legacy_added_file()
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8-sig"))
                if not isinstance(data, dict) or not isinstance(data.get("connectors"), list):
                    raise ValueError("not a folder list")
            except (OSError, ValueError):
                return 500, {"ok": False, "error": "could not read the folders added earlier; nothing was changed"}
        else:
            data = {"connectors": []}
        for s in current.sources:
            if _real_key(str(s.root)) == rk:
                return 200, {"ok": True, "added": {"id": s.id, "name": s.title, "path": str(s.root)}, "duplicate": True}
        import secrets as _secrets
        ids = {s.id for s in current.sources} | {str(r.get("id")) for r in data["connectors"] if isinstance(r, dict)}
        sid = _secrets.token_hex(4)
        while sid in ids:
            sid = _secrets.token_hex(4)
        row = {"id": sid, "name": " ".join((name or root.name or "Folder").split())[:48], "path": str(root), "icon": ""}
        data["connectors"].append(row)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")
        tmp.replace(p)
        _ENGINE = None
        _REG_SIG = None
    return 200, {"ok": True, "added": row}


def engine() -> find_engine.Engine:
    global _ENGINE, _REG_SIG
    with _ELOCK:
        reg = _registry_path()
        sig = _file_sig(reg)
        if _ENGINE is None or (reg is not None and sig != _REG_SIG):
            if reg is not None and reg.is_file():
                _ENGINE = find_engine.Engine.from_connectors(reg)
                _REG_SIG = sig
            else:
                _ENGINE = find_engine.Engine.from_yaml()
                _REG_SIG = None
                if _legacy_host():
                    for row in _read_legacy_added():
                        raw = str(row["path"])
                        if find_engine.fs.is_clasped_path(raw):
                            continue
                        if any(s.id == str(row["id"]) or _real_key(str(s.root)) == _real_key(raw) for s in _ENGINE.sources):
                            continue
                        _ENGINE.sources.append(find_engine.Source(
                            str(row["id"]), "folder", raw, str(row.get("name") or Path(raw).name), True, ""))
            _ENGINE.load_state(STATE_FILE)  # her on/off toggles; sources.yaml keeps the defaults
            _ENGINE.background = True  # answer from the last index while a fresh one builds
        return _ENGINE


def _sources_out(e: find_engine.Engine, locked: bool = False) -> dict:
    """Each source with a state: on (indexed, rows), off, missing (folder not there now), indexing."""
    live = {s["id"]: s for s in e.status()}
    prog = e.progress()
    out = []
    for s in e.sources:
        st = live.get(s.id) or {}
        if not s.on:
            state = "off"
        elif not s.root.is_dir():
            state = "missing"
        elif not st.get("on") or st.get("error"):
            state = "indexing"  # just turned on (or just came back): the next index brings it in
        else:
            state = "on"
        # no disk path goes out: the page names a source by its title, never by where it lives on this PC
        out.append({"id": s.id, "title": s.title or s.id, "kind": s.kind, "on": s.on, "default_on": s.default_on,
                    "state": state, "note": s.note,
                    "rows": (prog["rows"] if state == "indexing" and prog["src"] == s.id else st.get("rows")),
                    "ms": st.get("ms")})
    return {"ok": True, "sources": out, "building": prog["building"], "locked": locked}


IMG_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
             ".webp": "image/webp", ".svg": "image/svg+xml", ".bmp": "image/bmp", ".avif": "image/avif",
             ".ico": "image/x-icon"}
ASSET_MAX = 25 * 1024 * 1024
_ABS_RE = re.compile(r"^([A-Za-z]:|[\\/]|[A-Za-z][A-Za-z0-9+.\-]*:)")


def asset_path(e: find_engine.Engine, key: str, rel: str) -> tuple[int, Path | str]:
    """(200, file) for an image the page at view KEY links by a relative path; else (code, reason).
    The file must sit inside a source that is on (its root exists), outside never: and codeword-locked
    folders, and be an image type under ASSET_MAX. FIND serves nothing else from disk."""
    doc = e.snapshot()["views"].get(key or "")
    rel = (rel or "").split("#", 1)[0].split("?", 1)[0].strip()
    if not doc:
        return 404, "no such page"
    if not rel or "\0" in rel or _ABS_RE.match(rel):
        return 400, "relative image paths only"
    raw_target = Path(doc).parent / rel
    if find_engine.fs.is_clasped_path(raw_target):
        return 403, "locked"
    try:
        target = raw_target.resolve()
    except (OSError, RuntimeError, ValueError):
        return 400, "bad path"
    if find_engine.fs.is_clasped_path(target):
        return 403, "locked"
    if target.suffix.lower() not in IMG_TYPES:
        return 403, "images only"
    root = None
    for s in e.sources:
        if s.on and s.root.is_dir():
            r = s.root.resolve()
            if r in target.parents:
                root = r
                break
    if root is None or e._never(str(target)):
        return 403, "outside the sources that are on"
    ns = e._ns()
    if find_engine.fs.codeword_locked(target.parent, root, ns["meta_codeword"], ns["parse_fm"], {}):
        return 403, "locked"
    try:
        if not target.is_file() or target.stat().st_size > ASSET_MAX:
            return 404, "no such image"
    except OSError:
        return 404, "no such image"
    return 200, target


def display_path(e: find_engine.Engine, x: dict) -> tuple[str, str]:
    """(source title, path inside that source) for a result: never the full disk path.
    A file outside every source falls back to its bare file name."""
    raw = str(x.get("path") or "")
    if not raw:
        return "", ""
    try:
        target = Path(raw).resolve()
    except (OSError, RuntimeError, ValueError):
        return "", Path(raw.replace("\\", "/")).name
    srcs = list(e.sources)
    srcs.sort(key=lambda s: 0 if s.id == x.get("src") else 1)  # its own source first, then any root that holds it
    for s in srcs:
        try:
            return s.title or s.id, target.relative_to(s.root.resolve()).as_posix()
        except (OSError, RuntimeError, ValueError):
            continue
    return "", target.name


def rosedoc_folder(e: find_engine.Engine, key: str) -> str:
    """The .rosedoc folder that holds view KEY, for the desk's open-in-roseDOC hand-off; "" if it is not one."""
    doc = e.snapshot()["views"].get(key or "")
    if not doc:
        return ""
    p = Path(doc)
    for cand in (p, p.parent):
        if cand.name.lower().endswith(".rosedoc") and cand.is_dir():
            return str(cand.resolve())
    return ""


def _view_out(v: dict, e: find_engine.Engine | None = None) -> dict:
    row, x = v["row"], v["x"]
    keep = ("title", "address", "href", "host", "host_title", "crate", "where", "hidden")
    out = {k: row.get(k) for k in keep}
    out["facts"] = {k: (sorted(x[k]) if isinstance(x.get(k), (set, frozenset)) else x.get(k))
                    for k in ("src", "kind", "ext", "mtime", "created", "author", "type", "tags", "pins", "cites",
                              "crate_refs", "words", "fields", "devops")}
    out["src_title"], out["path"] = display_path(e, x) if e is not None else ("", "")
    out["text"] = v.get("text") or ""
    out["notes"] = v.get("notes") or []
    out["threads"] = v.get("threads") or []
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "FIND/1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _bytes(self, code: int, ctype: str, data: bytes) -> None:
        self._send(code, data, ctype)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _let_in(self) -> bool:
        if lan_gate.is_local(self):
            return True
        if not LAN_PASS:  # on the LAN with no passphrase: nobody but this PC
            self.close_connection = True
            self._json(403, {"ok": False, "error": "FIND is local only"})
            return False
        return lan_gate.gate(self, LAN_PASS, "fnd_lan", "FIND")

    def do_POST(self) -> None:
        if not self._let_in():
            return
        # read the body whatever happens, so a refused POST cannot leave bytes on a kept-alive connection
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > 4096:
            self.close_connection = True
            self._json(413, {"ok": False, "error": "too big"})
            return
        raw = self.rfile.read(n) if n > 0 else b""
        # the one write: a source on/off toggle into FIND's own state file (never her pages, never sources.yaml).
        # It changes the search for everyone, the desk copy too, so only this PC may do it (FND-I).
        upath = urlparse(self.path).path
        if upath.startswith("/api/sources") and not lan_gate.is_local(self):
            self._json(403, {"ok": False, "error": SOURCES_LOCKED})
            return
        if upath == "/api/sources/toggle" and self.headers.get("X-FIND") == "1":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
                on = body.get("on") if isinstance(body, dict) else None
                if not isinstance(on, bool):  # "false" (a string) or a missing key used to flip a source
                    raise ValueError("on must be true or false")
                ok = engine().set_on(str(body.get("id") or ""), on)
            except (ValueError, OSError) as e:
                self._json(400, {"ok": False, "error": str(e)})
                return
            if not ok:
                self._json(404, {"ok": False, "error": "no such source"})
                return
            self._json(200, _sources_out(engine(), locked=False))
            return
        if upath == "/api/sources/add" and self.headers.get("X-FIND") == "1":
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
                if not isinstance(body, dict):
                    raise ValueError("object required")
            except ValueError as e:
                self._json(400, {"ok": False, "error": str(e)})
                return
            code, res = _add_folder_to_registry(str(body.get("path") or ""), str(body.get("name") or ""))
            if code == 200:
                res.update(_sources_out(engine(), locked=False))
            self._json(code, res)
            return
        self._json(405, {"ok": False, "error": "FIND is read-only"})

    def _no_write(self) -> None:
        self.close_connection = True  # any body left unread must not leak into the next request on this socket
        if not lan_gate.is_local(self) and not self._let_in():
            return
        if urlparse(self.path).path.startswith("/api/sources") and not lan_gate.is_local(self):
            self._json(403, {"ok": False, "error": SOURCES_LOCKED})
            return
        self._json(405, {"ok": False, "error": "FIND is read-only"})

    do_PUT = do_DELETE = do_PATCH = _no_write

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if not self._let_in():
            return
        u = urlparse(self.path)
        path, qs = u.path, parse_qs(u.query, keep_blank_values=False)
        one = lambda k, d="": (qs.get(k) or [d])[0]  # noqa: E731
        try:
            if path == "/api/health":
                self._json(200, {"ok": True, "sku": SKU, "port": PORT, "lan": bool(LAN_PASS) and HOST != "127.0.0.1"})
            elif path == "/api/search":
                try:
                    limit = max(1, min(200, int(one("limit", "30"))))
                except ValueError:
                    limit = 30
                params = {k: qs[k] for k in PARAM_KEYS if k in qs}  # lists: repeated params stay apart
                out = engine().search(one("q"), params, limit=limit)
                out["ok"] = True
                out["devops_port"] = DEVOPS_PORT
                self._json(200, out)
            elif path == "/api/asset":
                code, got = asset_path(engine(), one("k"), one("p"))
                if code != 200:
                    self._json(code, {"ok": False, "error": got})
                else:
                    data = got.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", IMG_TYPES[got.suffix.lower()])
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "private, max-age=300")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(data)
            elif path == "/api/view":
                v = engine().view(one("k"))
                if v is None:
                    self._json(404, {"ok": False, "error": "not found (or locked / hidden)"})
                else:
                    self._json(200, {"ok": True, "devops_port": DEVOPS_PORT, **_view_out(v, engine())})
            elif path == "/api/rosedoc":
                # Only this computer may learn the folder, and only when asked to open it in roseDOC.
                if not lan_gate.is_local(self):
                    self._json(403, {"ok": False, "error": "local only"})
                else:
                    folder = rosedoc_folder(engine(), one("k"))
                    self._json(200 if folder else 404, {"ok": bool(folder), "folder": folder})
            elif path == "/api/sources":
                self._json(200, _sources_out(engine(), locked=not lan_gate.is_local(self)))
            elif path == "/api/vocab":
                try:
                    top = max(1, min(200, int(one("top", "25"))))
                except ValueError:
                    top = 25
                self._json(200, {"ok": True, **engine().vocab().overview(top)})
            elif path in ("/api/vocab/values", "/api/vocab/suggest"):
                try:
                    limit = max(1, min(100, int(one("limit", "12"))))
                except ValueError:
                    limit = 12
                facet = one("facet") or (("field:" + one("field")) if one("field") else "field")
                self._json(200, {"ok": True, **engine().vocab().suggest(facet, one("q"), limit)})
            elif path == "/favicon.ico":
                self.send_response(204)
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif path == "/api/syntax":
                self._json(200, {"ok": True, "text": fq.__doc__ or ""})
            elif path.startswith("/skins/") and _dsc_serve is not None and _dsc_serve.try_serve(self, path, start=HERE):
                pass
            else:
                name = "index.html" if path in ("/", "/index.html", "/view") else path.lstrip("/")
                f = (ROM / name).resolve()
                if ROM.resolve() not in f.parents or not f.is_file():
                    self._json(404, {"ok": False, "error": "not found"})
                    return
                self._send(200, f.read_bytes(), TYPES.get(f.suffix.lower(), "application/octet-stream"))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # a bad query must not drop the server
            try:
                self._json(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})
            except Exception:
                pass


LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


def bind_refusal(host: str, lan_pass: str) -> str:
    """Why this server must not bind `host`, or "" when it may. Anything but loopback needs the LAN passphrase."""
    if host in LOOPBACK_HOSTS:
        return ""
    if not lan_pass:
        return (f"FIND: refusing to bind {host} without a LAN passphrase "
                "(set FIND_LAN_FILE to a *.local file with SURFACE_LAN_PASS=)")
    return ""


def main() -> None:
    why = bind_refusal(HOST, LAN_PASS)
    if why:
        print(why, file=sys.stderr, flush=True)
        raise SystemExit(2)
    threading.Thread(target=lambda: engine().snapshot(), daemon=True).start()  # warm the index
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    lan = "LAN gate on" if HOST not in LOOPBACK_HOSTS else "loopback"
    print(f"FIND {SKU} on http://{HOST}:{PORT}/ ({lan}) lib={LIB}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
